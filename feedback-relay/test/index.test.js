// node --test feedback-relay/test: the relay checks feedback and hands it to Mailgun (fetch stubbed).
import { test } from "node:test";
import assert from "node:assert/strict";
import worker, { validate, mail } from "../src/index.js";

const good = {
  app: "Amadeus DMX", kind: "problem", message: "The wall flickers\nat the drop", details: ["macOS 26.2"],
  version: "1.12.0", platform: "Mac", replyTo: "dj@example.com",
};
const env = {
  MAILGUN_API_KEY: "key-test", MAILGUN_DOMAIN: "mg.example.com", MAILGUN_REGION: "eu",
  FEEDBACK_TO: "dmxamadeus@gmail.com", FEEDBACK_FROM: "Amadeus DMX <feedback@mg.example.com>",
  FEEDBACK_LIMIT: { limit: async () => ({ success: true }) },
};
const post = (body, headers = {}) => new Request("https://relay.example/send", {
  method: "POST", headers: { "content-type": "application/json", ...headers },
  body: typeof body === "string" ? body : JSON.stringify(body),
});

function stubFetch(status = 200) {
  const calls = [];
  globalThis.fetch = async (url, init) => { calls.push({ url, init }); return new Response("{}", { status }); };
  return calls;
}

test("validate takes feedback and refuses the rest", () => {
  assert.ok(validate(good).feedback);
  assert.ok(validate({ ...good, version: "0.0.0-dev.900" }).feedback);
  assert.match(validate({ ...good, app: "x" }).error, /Amadeus DMX/);
  assert.match(validate({ ...good, kind: "spam" }).error, /kind/);
  assert.match(validate({ ...good, message: "  " }).error, /empty/);
  assert.match(validate({ ...good, message: "x".repeat(5001) }).error, /longer/);
  assert.match(validate({ ...good, replyTo: "a@b\nBcc: x@y.z" }).error, /address/);
  assert.match(validate({ ...good, details: Array(21).fill("x") }).error, /details/);
  assert.ok(validate({ ...good, replyTo: "" }).feedback);
});

test("the mail reads like the apps' own", () => {
  const m = mail(validate(good).feedback);
  assert.equal(m.subject, "Amadeus DMX 1.12.0 (Mac) · Problem: The wall flickers");
  assert.equal(m.text, "The wall flickers\nat the drop\n\n--\nmacOS 26.2\nReply to: dj@example.com\n");
});

test("sends through Mailgun's EU host with Reply-To", async () => {
  const calls = stubFetch();
  const res = await worker.fetch(post(good), env);
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { ok: true });
  assert.equal(calls[0].url, "https://api.eu.mailgun.net/v3/mg.example.com/messages");
  const f = calls[0].init.body;
  assert.equal(f.get("to"), "dmxamadeus@gmail.com");
  assert.equal(f.get("h:Reply-To"), "dj@example.com");
  assert.equal(calls[0].init.headers.authorization, "Basic " + btoa("api:key-test"));
});

test("refuses without sending", async () => {
  const calls = stubFetch();
  assert.equal((await worker.fetch(post({ ...good, kind: "x" }), env)).status, 400);
  assert.equal((await worker.fetch(post("not json"), env)).status, 400);
  assert.equal((await worker.fetch(new Request("https://relay.example/send"), env)).status, 405);
  assert.equal((await worker.fetch(new Request("https://relay.example/"), env)).status, 404);
  const limited = { ...env, FEEDBACK_LIMIT: { limit: async () => ({ success: false }) } };
  assert.equal((await worker.fetch(post(good), limited)).status, 429);
  assert.equal((await worker.fetch(post(good), { ...env, MAILGUN_API_KEY: "" })).status, 500);
  assert.equal(calls.length, 0);
});

test("a Mailgun refusal is a 502 the app can show", async () => {
  stubFetch(401);
  const res = await worker.fetch(post(good), env);
  assert.equal(res.status, 502);
  assert.match((await res.json()).error, /401/);
});
