// Mock harness for workflows/orchaex-run.js.
// Runs the workflow body with mocked runtime globals and asserts on the
// returned object and on the sequence of agent calls.
// Usage: node workflows/tests/mock_run.js
"use strict";

const fs = require("fs");
const path = require("path");
const assert = require("assert");

const SCRIPT = path.join(__dirname, "..", "orchaex-run.js");
const source = fs.readFileSync(SCRIPT, "utf8");
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;

if (!/^export const meta = /.test(source)) throw new Error("script must begin with `export const meta = `");
const body = source.replace(/^export const meta = /, "const meta = ");
const compiled = new AsyncFunction("agent", "parallel", "pipeline", "phase", "log", "args", body);

const phasesUsed = new Set();

async function run(args, responder) {
  const calls = [];
  const phaseCalls = [];
  const logs = [];
  async function agent(prompt, opts) {
    assert.ok(opts && typeof opts === "object", "agent called without opts");
    for (const k of ["label", "phase", "model", "agentType"]) assert.ok(typeof opts[k] === "string" && opts[k], "agent opts missing " + k + " (" + JSON.stringify(opts) + ")");
    assert.ok(opts.schema && opts.schema.type === "object", "agent " + opts.label + " has no object schema");
    assert.ok(typeof prompt === "string" && prompt.length > 0, "empty prompt for " + opts.label);
    phasesUsed.add(opts.phase);
    const call = { label: opts.label, phase: opts.phase, model: opts.model, agentType: opts.agentType, prompt };
    calls.push(call);
    return responder(call, calls);
  }
  async function parallel(thunks) {
    return Promise.all(thunks.map((t) => Promise.resolve().then(t).catch(() => null)));
  }
  async function pipeline(items, ...stages) {
    return Promise.all(items.map(async (item, i) => {
      let prev = item;
      for (const s of stages) {
        try { prev = await s(prev, item, i); } catch (e) { return null; }
      }
      return prev;
    }));
  }
  function phase(title) { phasesUsed.add(title); phaseCalls.push(title); }
  function log(m) { logs.push(m); }
  const result = await compiled(agent, parallel, pipeline, phase, log, args);
  return { result, calls, phaseCalls, logs };
}

// ---- fixtures ----
const baseArgs = (extra) => Object.assign({
  goal: "Add a greeting module and wire it into the CLI.",
  goalTruths: ["greet() returns the greeting", "the CLI prints the greeting"],
  tasks: [
    { id: "A", title: "greeting module", scope: "src/greet.js", accept: ["greet('x') returns 'hello x'"], prove: "npm test -- greet" },
    { id: "B", title: "CLI wiring", scope: "src/cli.js", accept: ["cli prints hello"], prove: "npm test -- cli", constraints: "no new deps" }
  ],
  howToRun: "node src/cli.js",
  startRef: "abc123"
}, extra || {});

const DONE = { status: "DONE", changed: ["f.js"], tests: "2 passed", deviations: "none", deferred: "none", concerns: "none" };
const CLEAN = { specPass: true, qualityPass: true, findings: [] };
const HOLDS = { truths: [{ truth: "t1", holds: true, evidence: "ok" }, { truth: "t2", holds: true, evidence: "ok" }], integration: [] };
const FINDING = { severity: "Important", where: "src/greet.js:3", text: "off by one", fix: "use <=" };
const MINOR = { severity: "Minor", where: "src/greet.js:9", text: "naming", fix: "rename" };

function responder(over) {
  return (call, calls) => {
    const kind = call.label.split(":")[0];
    if (over && over[kind]) {
      const r = over[kind](call, calls);
      if (r !== undefined) return r;
    }
    switch (kind) {
      case "plan-check": return { verdict: "READY", defects: [] };
      case "exec": case "fix": return DONE;
      case "review": case "rereview": return CLEAN;
      case "validate": return { confirmed: true, evidence: "seen at line 3" };
      case "verify": return HOLDS;
      default: throw new Error("unexpected agent label " + call.label);
    }
  };
}
const labels = (calls) => calls.map((c) => c.label);
const count = (calls, kind) => calls.filter((c) => c.label.split(":")[0] === kind).length;
const RESULT_KEYS = ["ok", "level", "planCheck", "tasks", "dropped", "parked", "minor", "verification", "summary"];
function assertShape(r) {
  for (const k of RESULT_KEYS) assert.ok(k in r, "result missing key " + k);
  for (const t of r.tasks) for (const k of ["id", "status", "changed", "tests", "deviations", "deferred", "concerns", "fixRounds"]) assert.ok(k in t, "task entry missing " + k);
  assert.strictEqual(typeof r.summary, "string");
}

// ---- scenarios ----
const scenarios = [];
const scenario = (name, fn) => scenarios.push({ name, fn });

scenario("a1 happy path, level standard", async () => {
  const { result, calls } = await run(baseArgs(), responder());
  assertShape(result);
  assert.strictEqual(result.ok, true);
  assert.strictEqual(result.level, "standard");
  assert.deepStrictEqual(labels(calls), ["plan-check", "exec:A", "exec:B", "review:batch", "verify"]);
  assert.ok(calls.every((c) => c.model === "opus"));
  assert.strictEqual(calls[0].agentType, "reviewer");
  assert.strictEqual(calls[1].agentType, "executor");
  const p = calls[1].prompt;
  for (const s of ["Add a greeting module", "src/greet.js", "greet('x') returns 'hello x'", "npm test -- greet", "verbatim", "frozen"]) assert.ok(p.includes(s), "exec prompt lacks " + s);
});

scenario("a2 happy path, level full", async () => {
  const { result, calls } = await run(baseArgs({ level: "full" }), responder());
  assert.strictEqual(result.ok, true);
  assert.deepStrictEqual(labels(calls), ["plan-check", "exec:A", "review:task-A", "exec:B", "review:task-B", "verify"]);
  assert.strictEqual(calls[calls.length - 1].model, "fable");
});

scenario("a3 happy path, level lite", async () => {
  const { result, calls } = await run(baseArgs({ level: "lite" }), responder());
  assert.strictEqual(result.ok, true);
  assert.strictEqual(result.planCheck.verdict, "SKIPPED");
  assert.deepStrictEqual(labels(calls), ["exec:A", "exec:B", "verify"]);
  assert.strictEqual(calls[2].model, "opus");
});

scenario("b bad args make no agent calls", async () => {
  const bad = [undefined, null, {}, baseArgs({ goal: "" }), baseArgs({ goalTruths: [] }), baseArgs({ tasks: [] }),
    baseArgs({ level: "max" }), baseArgs({ tasks: [{ id: "A", title: "t", scope: "s", prove: "p" }] })];
  for (const a of bad) {
    const { result, calls } = await run(a, responder());
    assert.strictEqual(calls.length, 0, "agent called for bad args " + JSON.stringify(a));
    assert.strictEqual(result.ok, false);
    assert.ok(typeof result.error === "string" && result.error.length > 0);
  }
  const { result } = await run(baseArgs({ tasks: [{ id: "A", title: "t", scope: "s", prove: "p" }] }), responder());
  assert.ok(result.error.includes("tasks[0].accept"), result.error);
});

scenario("c plan REVISE returns early", async () => {
  const defects = [{ severity: "Critical", text: "truth 2 has no task" }];
  const { result, calls } = await run(baseArgs(), responder({ "plan-check": () => ({ verdict: "REVISE", defects }) }));
  assert.deepStrictEqual(result, { ok: false, stage: "plan-check", defects });
  assert.deepStrictEqual(labels(calls), ["plan-check"]);
  const n = await run(baseArgs(), responder({ "plan-check": () => null }));
  assert.strictEqual(n.result.stage, "plan-check");
  assert.deepStrictEqual(labels(n.calls), ["plan-check"]);
});

scenario("d BLOCKED task stops later tasks", async () => {
  const three = baseArgs();
  three.tasks.push({ id: "C", title: "docs", scope: "docs/", accept: ["documented"], prove: "grep greet docs" });
  const { result, calls } = await run(three, responder({ exec: (c) => (c.label === "exec:B" ? Object.assign({}, DONE, { status: "BLOCKED" }) : undefined) }));
  assertShape(result);
  assert.strictEqual(result.ok, false);
  assert.ok(!labels(calls).includes("exec:C"));
  assert.deepStrictEqual(result.tasks.map((t) => t.status), ["DONE", "BLOCKED"]);
  const n = await run(baseArgs({ level: "lite" }), responder({ exec: (c) => (c.label === "exec:A" ? null : undefined) }));
  assert.strictEqual(n.result.ok, false);
  assert.ok(!labels(n.calls).includes("exec:B"));
});

scenario("e confirmed finding fixed in one round", async () => {
  const { result, calls } = await run(baseArgs(), responder({ review: () => ({ specPass: true, qualityPass: false, findings: [FINDING, MINOR] }) }));
  assert.strictEqual(result.ok, true);
  assert.deepStrictEqual(labels(calls), ["plan-check", "exec:A", "exec:B", "review:batch", "validate:batch:r0:1", "fix:batch:r1", "rereview:batch:r1", "verify"]);
  const fix = calls.find((c) => c.label === "fix:batch:r1");
  assert.strictEqual(fix.agentType, "executor");
  assert.strictEqual(fix.model, "opus");
  assert.ok(fix.prompt.includes("off by one"));
  assert.ok(!fix.prompt.includes("naming"), "minor finding must not be sent to fix");
  assert.deepStrictEqual(result.tasks.map((t) => t.fixRounds), [1, 1]);
  assert.strictEqual(result.minor.length, 1);
  assert.strictEqual(result.parked.length, 0);
});

scenario("f unconfirmed finding is dropped, no fix", async () => {
  const { result, calls } = await run(baseArgs(), responder({
    review: () => ({ specPass: true, qualityPass: false, findings: [FINDING] }),
    validate: () => ({ confirmed: false, evidence: "guard at line 2" })
  }));
  assert.strictEqual(count(calls, "fix"), 0);
  assert.strictEqual(result.dropped.length, 1);
  assert.strictEqual(result.dropped[0].text, "off by one");
  assert.strictEqual(result.ok, true);
});

scenario("g finding never clears, parked after 5 rounds", async () => {
  const stuck = () => ({ specPass: true, qualityPass: false, findings: [FINDING] });
  const { result, calls } = await run(baseArgs(), responder({ review: stuck, rereview: stuck }));
  const fixes = calls.filter((c) => c.label.startsWith("fix:"));
  assert.deepStrictEqual(fixes.map((c) => c.model), ["opus", "opus", "opus", "fable", "fable"]);
  assert.ok(fixes.every((c) => c.agentType === "executor"));
  assert.strictEqual(count(calls, "rereview"), 5);
  assert.strictEqual(count(calls, "validate"), 6);
  const L = labels(calls);
  for (let n = 1; n <= 5; n++) {
    const rr = L.indexOf("rereview:batch:r" + n), v = L.indexOf("validate:batch:r" + n + ":1");
    assert.ok(rr >= 0 && v > rr, "re-review round " + n + " findings not validated");
    if (n < 5) assert.ok(L.indexOf("fix:batch:r" + (n + 1)) > v, "fix round " + (n + 1) + " dispatched before validation");
  }
  assert.strictEqual(result.parked.length, 1);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(result.tasks.map((t) => t.fixRounds), [5, 5]);
  assert.strictEqual(labels(calls)[labels(calls).length - 1], "verify");
  // Two serious findings get one validator each, dispatched together before any fix.
  let inFlight = 0, peak = 0;
  const two = await run(baseArgs(), responder({
    review: () => ({ specPass: false, qualityPass: false, findings: [FINDING, Object.assign({}, FINDING, { severity: "Critical", text: "crash" })] }),
    validate: () => { inFlight++; peak = Math.max(peak, inFlight); return Promise.resolve().then(() => { inFlight--; return { confirmed: true, evidence: "x" }; }); }
  }));
  assert.strictEqual(count(two.calls, "validate"), 2);
  assert.strictEqual(peak, 2, "validators did not run concurrently");
  assert.ok(two.calls.find((c) => c.label === "fix:batch:r1").prompt.includes("crash"));
});

const CRIT = { severity: "Critical", where: "src/cli.js:4", text: "crash on empty input", fix: "guard empty" };
scenario("k validator null twice parks the finding, no fix", async () => {
  const { result, calls } = await run(baseArgs(), responder({
    review: () => ({ specPass: false, qualityPass: false, findings: [CRIT] }), validate: () => null }));
  assertShape(result);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(labels(calls), ["plan-check", "exec:A", "exec:B", "review:batch", "validate:batch:r0:1", "validate:batch:r0:1:retry", "verify"]);
  assert.strictEqual(result.parked.length, 1);
  assert.strictEqual(result.parked[0].ruling, "unvalidated: validator returned no result");
  assert.strictEqual(result.dropped.length, 0);
});

scenario("l validator retry confirms, fix is dispatched", async () => {
  const { result, calls } = await run(baseArgs(), responder({
    review: () => ({ specPass: false, qualityPass: false, findings: [CRIT] }),
    validate: (c) => (c.label.endsWith(":retry") ? { confirmed: true, evidence: "line 4" } : null) }));
  assert.deepStrictEqual(labels(calls), ["plan-check", "exec:A", "exec:B", "review:batch", "validate:batch:r0:1", "validate:batch:r0:1:retry", "fix:batch:r1", "rereview:batch:r1", "verify"]);
  assert.strictEqual(result.ok, true);
  assert.strictEqual(result.parked.length, 0);
});

scenario("m BLOCKED fix stops the loop and parks findings", async () => {
  const stuck = () => ({ specPass: true, qualityPass: false, findings: [FINDING] });
  const { result, calls } = await run(baseArgs(), responder({ review: stuck, rereview: stuck,
    fix: () => Object.assign({}, DONE, { status: "BLOCKED" }) }));
  assert.strictEqual(count(calls, "fix"), 1);
  assert.strictEqual(count(calls, "rereview"), 0);
  assert.strictEqual(result.parked.length, 1);
  assert.strictEqual(result.parked[0].ruling, "fix stopped: BLOCKED");
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(result.tasks.map((t) => t.fixRounds), [1, 1]);
});

scenario("h failing goal truth makes ok false", async () => {
  const fail = { truths: [{ truth: "t1", holds: true, evidence: "ok" }, { truth: "t2", holds: false, failsAt: "3", evidence: "not imported" }], integration: [] };
  const { result } = await run(baseArgs(), responder({ verify: () => fail }));
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(result.verification, fail);
  const missing = await run(baseArgs(), responder({ verify: () => null }));
  assert.strictEqual(missing.result.ok, false);
});

scenario("i meta is a pure literal with phase titles matching used phases", async () => {
  const start = source.indexOf("{");
  let depth = 0, end = -1, quote = null;
  for (let i = start; i < source.length; i++) {
    const ch = source[i];
    if (quote) { if (ch === "\\") i++; else if (ch === quote) quote = null; continue; }
    if (ch === "\"" || ch === "'") quote = ch;
    else if (ch === "`") throw new Error("template string inside meta");
    else if (ch === "{") depth++;
    else if (ch === "}" && --depth === 0) { end = i; break; }
  }
  const lit = source.slice(start, end + 1);
  const stripped = lit.replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g, "S")
    .replace(/[A-Za-z_$][\w$]*\s*:/g, ":").replace(/\b(?:true|false|null)\b/g, "S").replace(/-?\d+(?:\.\d+)?/g, "S");
  assert.ok(/^[\s{}\[\],:S]*$/.test(stripped) && !/SS/.test(stripped.replace(/\s/g, "")), "meta is not a pure literal: " + stripped);
  const meta = Function("return (" + lit + ")")();
  assert.ok(meta.name && meta.description && Array.isArray(meta.phases));
  const titles = meta.phases.map((p) => p.title);
  const staticUsed = new Set([...source.matchAll(/\bphase(?:\(|:\s*)\s*"([^"]+)"/g)].map((m) => m[1]));
  assert.deepStrictEqual([...staticUsed].sort(), [...titles].sort(), "static phase strings differ from meta titles");
  assert.deepStrictEqual([...phasesUsed].sort(), [...titles].sort(), "phases used at runtime differ from meta titles");
});

scenario("j no Date.now, Math.random or new Date()", async () => {
  assert.ok(!/Date\.now/.test(source), "Date.now found");
  assert.ok(!/Math\.random/.test(source), "Math.random found");
  assert.ok(!/new\s+Date\s*\(/.test(source), "new Date( found");
});

(async () => {
  let failed = 0;
  for (const s of scenarios) {
    try { await s.fn(); console.log("PASS " + s.name); }
    catch (e) { failed++; console.log("FAIL " + s.name + ": " + (e && e.message ? e.message.split("\n")[0] : e)); }
  }
  console.log(scenarios.length - failed + "/" + scenarios.length + " scenarios passed");
  process.exit(failed ? 1 : 0);
})();
