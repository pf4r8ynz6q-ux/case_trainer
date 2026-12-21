// Cloudflare Worker in front of the Case Trainer container (the Flask site in ../Dockerfile).
// The Worker receives every request, starts the container if it is asleep, passes the Worker's
// settings and secrets to it as environment variables, and forwards the request to port 8080.
import { Container, ContainerProxy, getContainer } from "@cloudflare/containers";
import { runStatement } from "./d1-bridge.js";
import { cleanUp } from "./cleanup.js";
import { serveStatic } from "./static.js";

export { ContainerProxy }; // needed for the container to reach http://d1.worker (see below)

// The settings the site reads (see docs/WEB.md). Values that are not set are left out.
const FORWARDED = [
  "CT_SECRET_KEY", "CT_BASE_URL", "CT_PROXY", "CT_SITE_NAME", "CT_REGISTRATION",
  "CT_INVITE_CODE", "CT_D1_ACCOUNT_ID", "CT_D1_DATABASE_ID", "CT_D1_API_TOKEN", "CT_D1_API",
  "CT_MAIL", "CT_MAIL_FROM", "CT_SMTP_HOST", "CT_SMTP_PORT", "CT_SMTP_USER",
  "CT_SMTP_PASSWORD", "CT_TURNSTILE_SITE_KEY", "CT_TURNSTILE_SECRET",
];

const RETRIES = 3; // extra attempts when the container is not accepting connections yet
const RETRY_PAUSE_MS = 1500; // pause before attempt n is n * this
// Messages from the container library when nothing is listening yet (not when the site failed).
const NOT_CONNECTED = /failed to connect|not running|not listening|connection refused|starting|port/i;

export class CaseTrainerContainer extends Container {
  defaultPort = 8080; // gunicorn in the Dockerfile listens here
  sleepAfter = "20m"; // stop the container after 20 minutes without requests

  constructor(ctx, env) {
    super(ctx, env);
    this.envVars = Object.fromEntries(
      FORWARDED.filter((name) => env[name]).map((name) => [name, String(env[name])]),
    );
  }
}

// With CT_D1_API=http://d1.worker (wrangler.jsonc "vars") the site sends its SQL here, and the
// Worker runs it through the D1 binding "DB". Remove that variable to go back to the REST API.
CaseTrainerContainer.outboundByHost = {
  "d1.worker": (request, env) => runStatement(request, env.DB),
};

// /palette.css?v=<hash> never changes for a given hash, so Cloudflare's cache (only on a custom
// domain, not *.workers.dev) keeps it and the container is asked once per version and location.
async function cachedPalette(request, ctx) {
  const url = new URL(request.url);
  const wanted = request.method === "GET" && url.pathname === "/palette.css"
    && url.searchParams.has("v") && typeof caches !== "undefined";
  if (!wanted) return { hit: null, store: (response) => response };
  const key = new Request(url.toString(), { method: "GET" });
  const hit = await caches.default.match(key);
  return {
    hit,
    store: (response) => {
      if (response.status !== 200) return response;
      const headers = new Headers(response.headers);
      headers.delete("Set-Cookie"); // a cached copy must not hand one visitor's cookies to others
      headers.delete("Vary");
      const copy = new Response(response.body, { status: 200, headers });
      ctx.waitUntil(caches.default.put(key, copy.clone()));
      return copy;
    },
  };
}

// Server-Timing: the whole trip to the container as the Worker saw it (the site adds its own
// app and db times). "retries" counts reconnects while the container was waking up.
function withTiming(response, millis, retries) {
  const timed = new Response(response.body, response);
  const note = retries ? `;desc="after ${retries} reconnects"` : "";
  timed.headers.append("Server-Timing", `container;dur=${millis}${note}`);
  return timed;
}

export default {
  // Daily housekeeping (cron trigger in wrangler.jsonc): D1 only, the container stays asleep.
  async scheduled(event, env, ctx) {
    ctx.waitUntil(cleanUp(env.DB, Date.now() / 1000).then(
      (removed) => console.log("cleanup:", JSON.stringify(removed)),
      (error) => console.error("cleanup failed:", String((error && error.message) || error)),
    ));
  },

  async fetch(request, env, ctx) {
    const asset = await serveStatic(request, env); // CSS, JavaScript, images: no container needed
    if (asset) return asset;
    const cached = await cachedPalette(request, ctx);
    if (cached.hit) return cached.hit;
    // The site reads the visitor's address from X-Forwarded-For (login lockout, new-login
    // alerts). Cloudflare knows it; anything the visitor sent in that header is replaced.
    const headers = new Headers(request.headers);
    headers.set("X-Forwarded-For", request.headers.get("CF-Connecting-IP") || "");
    headers.set("X-Forwarded-Proto", "https");
    headers.set("X-Forwarded-Host", new URL(request.url).host);
    // One container serves everyone: all state is in D1, so it can be stopped and restarted.
    // Right after a restart (a new deploy, or waking from sleep) the first connection can fail
    // before gunicorn listens. A failure to connect means the request never reached the site,
    // so it is sent again, after a pause, up to RETRIES times (the body is kept for that).
    const body = ["GET", "HEAD"].includes(request.method) ? null : await request.arrayBuffer();
    const send = () => getContainer(env.CASE_TRAINER).fetch(
      // redirect "manual": the site's redirects (after login, after Start) must reach the
      // browser, which then moves to the new address; following them here would leave the
      // browser on the old address with the new page.
      new Request(request.url, { method: request.method, headers, body, redirect: "manual" }));
    let failure;
    const began = Date.now();
    for (let attempt = 0; attempt <= RETRIES; attempt += 1) {
      try {
        return withTiming(await cached.store(await send()), Date.now() - began, attempt);
      } catch (error) {
        failure = error;
        if (!NOT_CONNECTED.test(String((error && error.message) || error))) break;
        await new Promise((resolve) => setTimeout(resolve, RETRY_PAUSE_MS * (attempt + 1)));
      }
    }
    // Typically the container did not start (a missing secret, a wrong setting). The reason
    // goes to the Worker's logs (dashboard: Observability, or `npx wrangler tail`); visitors
    // see a plain page instead of Cloudflare's error 1101.
    console.error("container request failed:", failure && (failure.stack || failure.message || failure));
    return new Response("The site is not available right now. Please try again in a minute.",
      { status: 503, headers: { "Content-Type": "text/plain; charset=utf-8", "Retry-After": "30" } });
  },
};
