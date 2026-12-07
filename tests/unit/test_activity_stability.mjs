import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const web = path.join(root, "web");
// Compile the one module with tsc if needed — use node strip-types on Node 22+
const modPath = path.join(web, "components/activity-stability.ts");
let mod;
try {
  mod = await import(modPath);
} catch (e) {
  // Fallback: evaluate via tsx/tsc not available — reimplement import through temporary transpile
  const r = spawnSync(path.join(web, "node_modules/.bin/tsc"), [
    modPath, "--module", "esnext", "--target", "es2022", "--moduleResolution", "bundler",
    "--outDir", path.join(root, "tmp-activity-stability"), "--declaration", "false", "--skipLibCheck"
  ], { encoding: "utf8" });
  if (r.status !== 0) {
    console.error(r.stdout, r.stderr);
    process.exit(1);
  }
  mod = await import(path.join(root, "tmp-activity-stability/activity-stability.js"));
}

const { snapshotKey, withLinger, resetLingerMemory } = mod;

function item(partial) {
  return {
    source: "job", kind: "script_write.v2", label: "Writing", channel_id: null, channel_name: null,
    status: "running", stage: "write", detail: null, progress: null, counters: null,
    started_at: null, updated_at: null, worker_name: null, model: null, reason: null, partial: null,
    cancel: null, pause: null, resume: null, instruct: null, href: null, child: null, sources: null,
    ...partial,
  };
}
function snap(over = {}) {
  return { active: [], worker: null, recent: [], ideas: [], actions: [], channels: 1, cursor: "c1", ...over };
}

const a = snap({ active: [item({ id: "1", detail: "Writing outline" })] });
const b = snap({ active: [item({ id: "1", detail: "Writing outline" })] });
assert.equal(snapshotKey(a), snapshotKey(b));
const c = snap({ active: [item({ id: "1", detail: "Writing narration" })] });
assert.notEqual(snapshotKey(a), snapshotKey(c));

resetLingerMemory();
const prev = [item({ id: "child-1", source: "job" })];
withLinger([], prev, 1000);
assert.ok(withLinger(prev, [], 2000).some((x) => x.id === "child-1"));
resetLingerMemory();
const run = [item({ id: "run-1", source: "research_run" })];
withLinger([], run, 1000);
assert.ok(!withLinger(run, [], 2000).some((x) => x.id === "run-1"));

console.log("activity_stability_ok");
