// Run with: node --test tests/worker_cleanup.test.mjs   (the Worker's daily D1 cleanup)
import test from "node:test";
import assert from "node:assert/strict";
import { cleanUp } from "../worker/cleanup.js";

const NOW = 1_800_000_000; // seconds

function fakeDb(changes = 3) {
  const ran = [];
  return {
    ran,
    prepare: (sql) => ({ bind: (value) => ({
      run: async () => { ran.push([sql, value]); return { meta: { changes } }; },
    }) }),
  };
}

test("removes old attempts, expired tokens and abandoned rounds, and only those", async () => {
  const db = fakeDb();
  const removed = await cleanUp(db, NOW);
  assert.deepEqual(removed, { "old login attempts": 3, "expired tokens": 3, "abandoned rounds": 3 });
  const [attempts, tokens, rounds] = db.ran;
  assert.match(attempts[0], /^DELETE FROM login_attempts WHERE ts < \?$/);
  assert.equal(attempts[1], NOW - 2 * 86400); // the 15-minute lockout window is long past
  assert.match(tokens[0], /^DELETE FROM tokens WHERE expires < \?$/);
  assert.equal(tokens[1], NOW);
  assert.match(rounds[0], /^DELETE FROM rounds WHERE updated < \?$/);
  assert.equal(rounds[1], new Date((NOW - 30 * 86400) * 1000).toISOString());
  assert.equal(db.ran.length, 3); // no other statements: users and history are never touched
});

test("a missing change count counts as zero", async () => {
  const db = { prepare: () => ({ bind: () => ({ run: async () => ({}) }) }) };
  const removed = await cleanUp(db, NOW);
  assert.deepEqual(Object.values(removed), [0, 0, 0]);
});
