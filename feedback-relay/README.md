# Feedback relay

Help › Send Feedback… in the Mac and Windows apps posts the message here; this Cloudflare Worker mails it through
Mailgun to the feedback address. The Mailgun key lives only in Cloudflare, never in the apps (their source is public).

What keeps it from being abused: the recipient is fixed (`FEEDBACK_TO`), every message is checked (it must look like
Amadeus DMX feedback, 5,000 characters at most) and each address may send 3 messages a minute. The relay's URL being
known (anyone can read it from a built app) gives no more than that.

## Deploy (once)

1. **Mailgun**: add a sending domain (e.g. `mg.yourdomain.com`) and set its DNS records until it is verified.
   Make a *sending* API key for it (Domain settings › Sending keys). An EU account uses region `eu`.
2. **wrangler.toml**: set `MAILGUN_DOMAIN`, `MAILGUN_REGION` (`us` or `eu`) and `FEEDBACK_FROM`
   (an address on that domain). `FEEDBACK_TO` is where feedback arrives.
3. **Cloudflare** (a free account does):

   ```bash
   cd feedback-relay
   npx wrangler login
   npx wrangler secret put MAILGUN_API_KEY
   npx wrangler deploy
   ```

   `deploy` prints the address, like `https://amadeus-feedback.<you>.workers.dev`.
4. **GitHub**: add that address as the repository secret `FEEDBACK_RELAY` (Settings › Secrets and variables ›
   Actions). Releases built from then on send feedback themselves; without the secret, Send Feedback opens the
   person's mail app instead.

Check it: `curl -X POST https://amadeus-feedback.<you>.workers.dev/send -d '{}'` answers
`{"error":"Not feedback from Amadeus DMX."}`.

## Try it locally

```bash
npm test                # the checks, no network
npx wrangler dev        # the relay on http://127.0.0.1:8787 (real mails: needs the key in .dev.vars)
```

A build on your own computer finds the live relay in this repository's git config (shared by every worktree,
never committed): `git config amadeus.feedbackRelay https://amadeus-feedback.<you>.workers.dev`.

Point an app at a local relay for one run: Mac `open "Amadeus DMX.app" --args -feedbackRelay http://127.0.0.1:8787`,
Windows `AmadeusDMX.exe -feedbackRelay http://<mac>:8787`. A local build gets it from `FEEDBACK_RELAY=…` too
(`mac/build-app.sh`, `windows/build.ps1`).
