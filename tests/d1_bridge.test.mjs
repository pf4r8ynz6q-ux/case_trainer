// Run with: node --test tests/d1_bridge.test.mjs   (the Worker D1 bridge, against a stand-in)
import test from "node:test";
import assert from "node:assert/strict";
import { runStatement } from "../worker/d1-bridge.js";

const post = (body) => new Request("http://d1.worker/query", { method: "POST", body });

function fakeDb(handler) {
  return { prepare: (sql) => ({ bind: (...params) => ({ all: () => handler(sql, params) }) }) };
}

test("runs a statement and answers in the shape of the REST API", async () => {
  const seen = [];
  const db = fakeDb((sql, params) => {
    seen.push([sql, params]);
    return { results: [{ id: 1, name: "a" }], meta: { changes: 0 } };
  });
  const res = await runStatement(
    post('{"sql":"SELECT * FROM users WHERE id = ?","params":[1],"id":"abc"}'), db);
  const body = await res.json();
  assert.equal(res.status, 200);
  assert.deepEqual(seen, [["SELECT * FROM users WHERE id = ?", [1]]]);
  assert.equal(body.success, true);
  assert.equal(body.id, "abc"); // the answer says which request it belongs to
  assert.deepEqual(body.result[0].results, [{ id: 1, name: "a" }]);
});

test("a statement without parameters works", async () => {
  const db = fakeDb(() => ({ results: [] }));
  const body = await (await runStatement(post('{"sql":"DELETE FROM rounds"}'), db)).json();
  assert.deepEqual(body.result[0].results, []);
});

test("an SQL error becomes a 400 with the message, not an exception", async () => {
  const db = fakeDb(() => { throw new Error("D1_ERROR: no such column: x"); });
  const res = await runStatement(post('{"sql":"SELECT x","params":[],"id":"q9"}'), db);
  const body = await res.json();
  assert.equal(res.status, 400);
  assert.equal(body.id, "q9");
  assert.equal(body.success, false);
  assert.match(body.errors[0].message, /no such column/);
});

test("bad requests are refused", async () => {
  const db = fakeDb(() => assert.fail("must not run"));
  assert.equal((await runStatement(post("not json"), db)).status, 400);
  assert.equal((await runStatement(post('{"sql":5}'), db)).status, 400);
  assert.equal((await runStatement(post('{"sql":"x","params":"y"}'), db)).status, 400);
  assert.equal((await runStatement(new Request("http://d1.worker/", { method: "GET" }), db)).status, 405);
});
