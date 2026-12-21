// Lets the Case Trainer container use the Worker's D1 binding instead of Cloudflare's REST API.
//
// The container sends the same JSON it would send to the REST API ({"sql": ..., "params": [...]})
// to http://d1.worker/..., an address that only exists inside the container: Cloudflare hands
// the request to the Worker on the same machine, and the Worker runs it through the binding. That
// is a call inside the data centre (milliseconds) instead of a trip to api.cloudflare.com.
// The reply has the shape of the REST API's, so web/d1.py needs no other change.

const JSON_HEADERS = { "Content-Type": "application/json" };

function reply(status, body, id) {
  return new Response(JSON.stringify({ ...body, id }), { status, headers: JSON_HEADERS });
}

function failure(status, message, id) {
  return reply(status, { success: false, errors: [{ code: status, message }], result: [] }, id);
}

// Run one statement; `db` is the D1 binding (env.DB).
export async function runStatement(request, db) {
  if (request.method !== "POST") return failure(405, "POST only");
  let sql;
  let params;
  let id; // sent back unchanged, so the site can tell that this is the answer to its request
  try {
    ({ sql, params = [], id } = await request.json());
  } catch {
    return failure(400, "The request is not JSON");
  }
  if (typeof sql !== "string" || !Array.isArray(params)) {
    return failure(400, "Expected {sql: string, params: array}", id);
  }
  try {
    const out = await db.prepare(sql).bind(...params).all();
    return reply(200, {
      success: true, errors: [], messages: [],
      result: [{ success: true, results: out.results || [], meta: out.meta || {} }],
    }, id);
  } catch (error) {
    console.error("d1 bridge:", sql.slice(0, 80), String((error && error.message) || error));
    return failure(400, String((error && error.message) || error), id);
  }
}
