// Daily housekeeping of the D1 database, run by the Worker's cron trigger (wrangler.jsonc
// "triggers"). It uses the D1 binding directly, so the container is not started for it.
//
// Nothing here is needed for correctness: expired rows are ignored by the site. They only take
// up space, and login_attempts grows with every failed login (a bot can add many).

const DAY = 24 * 60 * 60;

// Each entry: what is removed, and the SQL. The parameter is the cutoff (seconds, or ISO text).
export const JOBS = [
  { name: "old login attempts", sql: "DELETE FROM login_attempts WHERE ts < ?",
    cutoff: (now) => now - 2 * DAY },
  { name: "expired tokens", sql: "DELETE FROM tokens WHERE expires < ?",
    cutoff: (now) => now },
  { name: "abandoned rounds", sql: "DELETE FROM rounds WHERE updated < ?",
    cutoff: (now) => new Date((now - 30 * DAY) * 1000).toISOString() },
];

// Run every job; `db` is the D1 binding and `now` the time in seconds. Returns what was removed.
export async function cleanUp(db, now) {
  const removed = {};
  for (const job of JOBS) {
    const out = await db.prepare(job.sql).bind(job.cutoff(now)).run();
    removed[job.name] = (out.meta && out.meta.changes) || 0;
  }
  return removed;
}
