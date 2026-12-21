// The feedback relay: the apps' Send Feedback window posts here, this sends the mail through Mailgun.
// The Mailgun key lives only here (a Worker secret), never in the apps: their source is public.
//
// POST /send  JSON {app, kind, message, details[], version, platform, replyTo?}
//   200 {ok: true}            sent
//   400 {error: "…"}          the request is not feedback (the app shows the reason)
//   429 {error: "…"}          too many from this address: try again later
//   502 {error: "…"}          Mailgun refused or could not be reached
//
// Settings (wrangler.toml [vars] and secrets, see README.md): MAILGUN_API_KEY (secret), MAILGUN_DOMAIN,
// MAILGUN_REGION ("us" or "eu"), FEEDBACK_TO, FEEDBACK_FROM; the rate limits are the FEEDBACK_LIMIT binding.

const KINDS = new Set(["problem", "compliment", "idea"]);
const PLATFORMS = new Set(["Mac", "Windows"]);
const MAX_MESSAGE = 5000;
const MAX_DETAILS = 20;
const MAX_DETAIL = 400;
const MAX_BODY = 32 * 1024;

const json = (status, body) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json; charset=utf-8" } });

/** The request as feedback, or the reason it isn't. Pure: tested on its own. */
export function validate(body) {
  if (!body || typeof body !== "object") return { error: "Not feedback." };
  const { app, kind, message, details = [], version, platform, replyTo = "" } = body;
  if (app !== "Amadeus DMX") return { error: "Not feedback from Amadeus DMX." };
  if (!KINDS.has(kind)) return { error: "Unknown kind of feedback." };
  if (!PLATFORMS.has(platform)) return { error: "Unknown system." };
  if (typeof version !== "string" || !/^\d+\.\d+(\.\d+)?([-+][\w.-]+)?$/.test(version)) return { error: "No app version." };
  if (typeof message !== "string" || !message.trim()) return { error: "The message is empty." };
  if (message.length > MAX_MESSAGE) return { error: `The message is longer than ${MAX_MESSAGE} characters.` };
  if (!Array.isArray(details) || details.length > MAX_DETAILS
      || details.some((d) => typeof d !== "string" || d.length > MAX_DETAIL)) return { error: "The details are not right." };
  if (typeof replyTo !== "string" || replyTo.length > 254
      || (replyTo && !/^[^\s@<>,;"]+@[^\s@<>,;"]+\.[^\s@<>,;"]+$/.test(replyTo))) return { error: "That email address doesn't look right." };
  return { feedback: { kind, message: message.trim(), details, version, platform, replyTo } };
}

const TITLES = { problem: "Problem", compliment: "Compliment", idea: "Idea" };

/** The mail: subject and text, as the apps' own mailto: fallback writes them. Pure. */
export function mail(f) {
  const first = f.message.split(/\r?\n/).find((l) => l.trim())?.trim() ?? "";
  const words = first.length > 60 ? first.slice(0, 57).trim() + "…" : first;
  const subject = `Amadeus DMX ${f.version} (${f.platform}) · ${TITLES[f.kind]}` + (words ? `: ${words}` : "");
  let text = f.message;
  if (f.details.length) text += "\n\n--\n" + f.details.join("\n");
  if (f.replyTo) text += `\nReply to: ${f.replyTo}`;
  return { subject, text: text + "\n" };
}

async function send(env, f) {
  const { subject, text } = mail(f);
  const form = new FormData();
  form.set("from", env.FEEDBACK_FROM);
  form.set("to", env.FEEDBACK_TO);
  form.set("subject", subject);
  form.set("text", text);
  form.set("o:tag", `feedback-${f.kind}`);
  if (f.replyTo) form.set("h:Reply-To", f.replyTo);
  const host = env.MAILGUN_REGION === "eu" ? "api.eu.mailgun.net" : "api.mailgun.net";
  return fetch(`https://${host}/v3/${env.MAILGUN_DOMAIN}/messages`, {
    method: "POST",
    headers: { authorization: "Basic " + btoa(`api:${env.MAILGUN_API_KEY}`) },
    body: form,
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/send") return json(404, { error: "Not here." });
    if (request.method !== "POST") return json(405, { error: "POST only." });
    if (!env.MAILGUN_API_KEY || !env.MAILGUN_DOMAIN || !env.FEEDBACK_TO || !env.FEEDBACK_FROM) {
      return json(500, { error: "The feedback relay is not set up yet." });
    }

    // a few per address per minute (the binding), and every message checked before anything is sent
    const ip = request.headers.get("cf-connecting-ip") ?? "unknown";
    if (env.FEEDBACK_LIMIT) {
      const { success } = await env.FEEDBACK_LIMIT.limit({ key: ip });
      if (!success) return json(429, { error: "Too many messages from here: try again in a minute." });
    }
    const raw = await request.text();
    if (raw.length > MAX_BODY) return json(400, { error: "The message is too long." });
    let body;
    try { body = JSON.parse(raw); } catch { return json(400, { error: "Not feedback." }); }
    const { feedback, error } = validate(body);
    if (error) return json(400, { error });

    let res;
    try { res = await send(env, feedback); } catch { return json(502, { error: "The mail service could not be reached." }); }
    if (!res.ok) {
      // Mailgun's reason, for `npx wrangler tail` (the app only hears the status)
      console.error("mailgun", res.status, (await res.text()).slice(0, 300));
      return json(502, { error: `The mail service refused it (${res.status}).` });
    }
    return json(200, { ok: true });
  },
};
