// Static files (CSS, JavaScript, images) from the Worker instead of the container.
//
// wrangler.jsonc's "assets" setting publishes web/static/ with the Worker. The site's pages ask for
// them at /static/<name>, so the prefix is dropped before the lookup. The pages add ?v=<hash of the
// file> to every address (web/__init__.py), so a changed file always has a new address and an
// unchanged one can be kept by browsers and Cloudflare for a year.

const PREFIX = "/static/";
const YEAR = "public, max-age=31536000, immutable";
const SHORT = "public, max-age=300";

// A Response for /static/<name>, or null when this request is not for a static file (or the file
// does not exist, in which case the container's own copy answers).
export async function serveStatic(request, env) {
  const url = new URL(request.url);
  const method = request.method;
  if (!env.ASSETS || !url.pathname.startsWith(PREFIX) || !["GET", "HEAD"].includes(method)) {
    return null;
  }
  let asset;
  try {
    asset = await env.ASSETS.fetch(new URL(url.pathname.slice(PREFIX.length - 1), url.origin));
  } catch (error) {
    console.error("static file lookup failed:", String((error && error.message) || error));
    return null; // the container still has the file
  }
  if (asset.status !== 200) return null;
  const response = new Response(asset.body, asset);
  response.headers.set("Cache-Control", url.searchParams.has("v") ? YEAR : SHORT);
  return response;
}
