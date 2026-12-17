// Cloudflare Worker in front of the Case Trainer container (the Flask site in ../Dockerfile).
// The Worker receives every request, starts the container if it is asleep, passes the Worker's
// settings and secrets to it as environment variables, and forwards the request to port 8080.
import { Container, getContainer } from "@cloudflare/containers";

// The settings the site reads (see docs/WEB.md). Values that are not set are left out.
const FORWARDED = [
  "CT_SECRET_KEY", "CT_BASE_URL", "CT_PROXY", "CT_SITE_NAME", "CT_REGISTRATION",
  "CT_INVITE_CODE", "CT_D1_ACCOUNT_ID", "CT_D1_DATABASE_ID", "CT_D1_API_TOKEN",
  "CT_MAIL", "CT_MAIL_FROM", "CT_SMTP_HOST", "CT_SMTP_PORT", "CT_SMTP_USER",
  "CT_SMTP_PASSWORD",
];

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

export default {
  async fetch(request, env) {
    // The site reads the visitor's address from X-Forwarded-For (login lockout, new-login
    // alerts). Cloudflare knows it; anything the visitor sent in that header is replaced.
    const headers = new Headers(request.headers);
    headers.set("X-Forwarded-For", request.headers.get("CF-Connecting-IP") || "");
    headers.set("X-Forwarded-Proto", "https");
    headers.set("X-Forwarded-Host", new URL(request.url).host);
    // One container serves everyone: all state is in D1, so it can be stopped and restarted.
    return getContainer(env.CASE_TRAINER).fetch(new Request(request, { headers }));
  },
};
