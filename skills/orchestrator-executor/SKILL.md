---
name: "orchestrator-executor"
description: "Use for complex multi-step work (multi-file code, builds, security audits, CTF/RE campaigns, several deliverables): plan as orchestrator, delegate to executor subagents, review and verify. Skip for quick tasks."
---

# Orchestrator / Executor

One controller plans, delegates and verifies. Fresh subagents do the work, one task each, and every result is checked against evidence before it counts.

## 0. Complexity gate (decide in one thought, never ask)

Use this skill ONLY if at least one holds:
- code changes across 3+ files, or a feature/build with 3+ dependent steps
- a security audit, vuln hunt, CTF/RE campaign, or incident investigation with several components
- 2+ deliverables, or work that splits into independent parallel tasks
- the main context would otherwise fill with long file reads or tool output

Otherwise answer directly, inline, no subagents. Questions, explanations, quick edits, single-file fixes and chat are daily work. Multi-agent runs cost roughly an order of magnitude more tokens than chat; spend them only where the value justifies it.

## 1. Roles and models

| Role | Who | Model |
|---|---|---|
| Orchestrator | main session | the strongest model available (default: Claude Fable; a session cannot switch its own model, so if it is on something else, continue and say so in one line) |
| Implementer / Executor | `executor` agent, fresh per task | `opus` |
| Reviewer, validator, refuter | `reviewer` agent, fresh, never the implementer | `opus` |
| Escalation / final verifier | `reviewer` or general-purpose | `fable` for security-critical work or after fix round 3; else `opus` |
| Explorer (read-only recon) | `Explore` agent | `opus` |

Always set `model` explicitly. If the `executor` and `reviewer` agent types are not listed in the session, use general-purpose subagents with the briefs in `references/roles.md`. A strong planner does not rescue a weak executor: do not drop the executor below `opus` unless the user asks.

Hard rules:
- Subagents never spawn subagents. Only the orchestrator dispatches.
- Implementers never review their own work; a separate agent always does.
- Parallel dispatch only for read-only work (recon, audit context, hunting, review) or implementers on disjoint files. Default: implementers run sequentially.

## 2. Harness level (pick the lightest that fits)

Structure costs tokens and time, and stronger models need less of it. Choose a level per run and write it in the ledger. What gets cut at lower levels is roles and review rounds, never verification.

| Level | Use when | What runs |
|---|---|---|
| `lite` | the work is well specified and a strong proving command exists | plan, executors, your own verification, goal-backward verification. No plan checker agent, no per-task or batch review |
| `standard` (default) | ordinary multi-file work | plan check, executors, one review over the batch, finding validation, fix loop, your own verification, goal-backward verification |
| `full` | hard, risky, cross-cutting or security-sensitive work | the same, with a review after every task and the final verifier on the strongest model |

Rules for choosing:
- Before adding a reviewer, ask whether a better proving command would catch the same thing. A test, lint rule or oracle is cheaper than an agent and runs every time. If no proving command exists for a task, building one is the first task.
- Move up a level when a run at the lower level let a real defect through; move down when reviews keep coming back clean. If you have eval results for this kind of task (`docs/EVALS.md` in the orchaex repo), let them decide.
- Security findings always get the refuter and the evidence standard, whatever the level.

## 3. The loop

1. **Ground truth and baseline.** Read the repo, logs, deployment state, scope. For broad targets send 2-3 explorers on different angles; each returns a short list of key files, which you then read yourself. Run the existing test suite or smoke check at the start commit and record the result in the ledger, so pre-existing failures are not blamed on tasks. State assumptions. Never plan from memory of the project.
2. **Plan.** Write tasks to the ledger (`references/ledger.md`): goal, exact scope, constraints, acceptance criteria, proving command. Also derive 3-7 goal truths: statements that must be observably true if the whole goal is met.
3. **Plan check.** Before any dispatch, build the coverage matrix: every requirement maps to a task and a proving command; no orphan tasks; no two tasks write the same file; no interface used that no task creates. For large or risky plans a fresh reviewer checks the plan instead of you. At most 3 revision rounds. Acceptance criteria are frozen once a task is dispatched: nobody weakens, edits or deletes a criterion or test to get a pass; changing one needs a logged ruling.
4. **Dispatch.** One implementer per task with a self-contained brief from `references/roles.md`. Pass artifacts as file paths, not pasted history. Record BASE commit (or file hashes) before dispatch.
5. **Handle status.** DONE: review. DONE_WITH_CONCERNS: read concerns and deviations, then review. NEEDS_CONTEXT: supply it, re-dispatch the same task. BLOCKED or STALLED: re-scope, split, or escalate the model; if still blocked, bring evidence to the user.
6. **Review (two stages, in order).** Stage A spec compliance: every criterion met, nothing extra. Stage B quality (code) or validity (security findings). Where the result can be run, the reviewer exercises the running artifact, not only the diff. Each criterion is pass or fail; one fail fails the task.
7. **Validate findings.** Before any fix is dispatched, each Critical or Important finding is confirmed against the code, by you for obvious ones or by a fresh agent otherwise. Unconfirmed findings are dropped with a one-line ruling. This stops fix loops chasing reviewer false positives.
8. **Fix loop.** Rounds 1-3: an implementer gets the validated findings, then a scoped re-review. Rounds 4-5: escalate one model tier. After round 5: park with a written ruling or stop and ask.
9. **Verify yourself.** Inspect the real diff or artifact and rerun the proving command. Record "claimed" vs "verified" separately.
10. **Goal-backward verification.** A fresh verifier starts from the assumption that the goal was NOT met and checks each goal truth: the artifact exists, is substantive (not a stub or placeholder), is wired in (imported, registered, called), and real data flows through it end to end. One fix wave, then report.

The steps above describe the `standard` level. At `lite`, steps 3, 6, 7 and 8 collapse into your own plan check and verification; at `full`, step 6 runs after every task.

**Orchestration in code.** When the plan is already written and the loop will run unattended or repeatedly, run it as a script instead of deciding each dispatch yourself: `workflows/orchaex-run.js` in the orchaex repo encodes these steps with fixed control flow (see its `docs/WORKFLOW.md`). Use prompt-driven orchestration when the plan is still moving.

References (read what applies before planning):
- Complex coding: `references/coding-playbook.md`
- Security, audits, CTF, RE, DFIR: `references/security-playbook.md`
- What goes into briefs, notes and your own context: `references/context.md`
- Ledger format and resuming: `references/ledger.md`

## 4. Autonomy and stop conditions

Run continuously; no check-in pauses between tasks. Decide ambiguities yourself and log `Ruling: <decision> | <why> | <cost if wrong>`.

If an ambiguity would change the architecture or the meaning of "done", ask once, before planning: at most 5 questions in one batch, ranked by impact, each with your recommended answer. Everything smaller is a ruling.

Stop and ask ONLY for: irreversible or destructive operations; anything touching systems outside authorized scope; push, merge, publish, deploy, or messages to others; credentials; or a plan so broken every path is a guess.

## 5. Red flags (each is a defect, not a shortcut)

- "I'll just fix it myself" mid-loop (pollutes orchestrator context; dispatch a fix instead, except trivial one-liners)
- Skipping re-review after a fix
- Dropping or downgrading a reviewer finding without a ruling
- A reviewer that lists real problems and then passes the task anyway
- Trusting an implementer's self-review or "tests pass" without evidence
- Editing a test or acceptance criterion so that it passes
- Accepting quoted tool output that no command actually produced
- Pasting accumulated history into a brief
- Calling a security finding real without a source-to-sink trace and a refutation attempt
- Rating severity without a devil's-advocate pass (models overrate severity)
- Reporting progress, passes, pushes or deployments you did not observe

## 6. Final report to the user

Outcome first. Then: what changed (files/commits), what was verified with evidence, claimed-but-unverified items, open rulings and parked findings, deferred pre-existing issues, risks, next step. Separate local work, pushed changes, CI status and production state. No step-by-step recap.

Credits: see `CREDITS.md`.
