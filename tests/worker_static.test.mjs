// Run with: node --test tests/worker_static.test.mjs   (the Worker's static files)
import test from "node:test";
import assert from "node:assert/strict";
import { serveStatic } from "../worker/static.js";

const files = { "/style.css": "body{}", "/index.png": "PNG" };
const env = {
  ASSETS: {
    fetch: async (url) => (new URL(url).pathname in files
      ? new Response(files[new URL(url).pathname], { headers: { ETag: '"x"' } })
      : new Response("nope", { status: 404 })),
  },
};
const get = (path, method = "GET") => new Request("https://site.test" + path, { method });

test("a versioned file is kept for a year", async () => {
  const res = await serveStatic(get("/static/style.css?v=abc123"), env);
  assert.equal(res.status, 200);
  assert.equal(await res.text(), "body{}");
  assert.match(res.headers.get("Cache-Control"), /immutable/);
});

test("an unversioned file is kept only briefly", async () => {
  const res = await serveStatic(get("/static/index.png"), env);
  assert.equal(res.headers.get("Cache-Control"), "public, max-age=300");
});

test("everything else goes to the container", async () => {
  assert.equal(await serveStatic(get("/quizzes"), env), null);
  assert.equal(await serveStatic(get("/static/missing.css"), env), null);
  assert.equal(await serveStatic(get("/static/style.css", "POST"), env), null);
  assert.equal(await serveStatic(get("/static/style.css"), {}), null); // no ASSETS binding
});

test("a failing asset lookup falls back to the container instead of failing the page", async () => {
  const broken = { ASSETS: { fetch: async () => { throw new Error("boom"); } } };
  assert.equal(await serveStatic(get("/static/style.css?v=1"), broken), null);
});
