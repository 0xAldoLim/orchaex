# Ledger

The ledger is the orchestrator's durable memory for the run. It survives context compaction and lets a later session resume without redoing work.

Location: `.orchestrator/<run-name>/progress.md` in the working repo (add `.orchestrator/` to `.git/info/exclude` so it is never committed), or the session working directory if there is no repo. Briefs and reports live next to it: `briefs/task-N.md`, `reports/task-N.md`, plus `research.md` when a research note was written.

## Format

```
# Ledger | run: <name> | started: <date>
Goal: <one paragraph>
Level: <lite | standard | full> | <why>
Goal truths: <3-7 statements that must be observably true at the end>
Scope (writable / authorized): <...>
Out of scope: <...>
Stop conditions: <...>
Start commit: <sha or "n/a">
Baseline: <suite or smoke command -> result at start commit; failing tests listed>

## Current state (rewrite this block, do not append to it)
<3-6 lines: where the run is, what is in flight, the next action>

## Plan check
- Coverage: <requirement -> task -> proving command>
- <conflict found> -> <resolution>

## Tasks
- [ ] Task 1: <title> | files: <...> | accept: <criteria, frozen at dispatch> | prove: <command>
- [x] Task 2: <title> | BASE..HEAD | verified: <command -> result>

## Rulings
- Ruling: <decision> | <why> | <cost if wrong>

## Failed approaches
- <what was tried> | <why it failed> | <evidence path>

## Deferred (pre-existing, not caused by this run)
- <issue> | <where> | <noticed by>

## Parked findings
- <finding> | <why parked> | <risk>

## Claimed vs verified
- <claim from subagent> | verified? yes/no | <evidence>
```

Only the Current state block is rewritten. Every other section is append-only, apart from ticking a task and filling in its result.

## Security and CTF runs: extra sections

```
## Coverage map
| File / component | Rank 1-5 | Hunter tactic | Status (not started / hunted / clean / candidate) |

## Hypothesis tree
- H1 <hypothesis> [open | in progress | dead | solved]
  - H1.1 <sub-hypothesis> [...] | evidence: <path>
  - H1.2 ...
- H2 ...

## Findings
- <id> | <location> | TRUE/FALSE POSITIVE | EXECUTED / REASONED-ONLY | <oracle output path>

## Precedents (false-positive rulings to reuse)
- <shape of the candidate> | <why it is not a bug here> | <file:line of the guard>
```

Tree rules: after each result, update only the leaf that was worked on (status, evidence, new child leaves). Do not restructure or delete branches; a dead branch stays, marked dead, with the reason. To choose the next step, list every open leaf, rank them by likelihood given the evidence so far, and take the top one.

## Resuming
If a ledger already exists for this run: read it fully, check `git log` and file state against it, rerun the baseline command, reconcile any task marked in-progress (re-review it, do not assume it finished), then continue from the first unchecked task or the top-ranked open leaf.

## Hygiene
Never run `git clean -fdx` or similar on the working tree while a ledger exists. Keep entries short; link to report files for detail.
