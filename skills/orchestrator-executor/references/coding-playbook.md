# Complex coding playbook

## Setup
- Work on a branch or git worktree, never directly on main/master without explicit consent.
- Confirm the real state: `git status`, current branch, CI config, how tests run, what is deployed. Do not assume.
- Create the ledger (`references/ledger.md`).
- **Baseline.** Run the existing suite (or a smoke check if there is none) at the start commit and record pass/fail counts and any failing test names in the ledger. A failure that was already there is a deferred item, not a task defect.

## Research before planning
For unfamiliar or large codebases, send 2-3 explorers on different angles (for example: how similar features are built, the data flow the change touches, tests and CI). Each returns 5-10 key files. Read those files yourself, then write a short research note next to the ledger: how the relevant part works today, the patterns to follow, the risks. Plan from the note. An error in research or in the plan multiplies into every task built on it, so this is where care pays most.

## Planning
Each task must be:
- small: 1-3 files, finishable in one implementer run
- testable: has a proving command with an observable pass condition
- ordered: dependencies explicit; interfaces produced by earlier tasks named for later ones

Write 3-7 goal truths for the whole change: what a user or caller can observably do when it is finished.

**Plan check** (record results in the ledger before Task 1; use the plan checker brief for large or risky plans, at most 3 rounds):
- coverage matrix: requirement -> task -> proving command, with no gaps and no orphan tasks
- two tasks writing the same file? merge or sequence them
- a task depending on an interface no task creates?
- acceptance criteria that contradict each other or the existing tests?
- a proving command that could not fail even if the work were wrong?
- hidden migrations, schema or config changes that touch existing data?
- anything requiring network, secrets, push or deploy? mark as a stop condition

Once a task is dispatched its acceptance criteria are frozen.

## Verification first
The checks the agents can run are worth more than the agents that review. Before dispatching implementation work, make sure the project can tell right from wrong on its own:
- Every task has a proving command. If the project has none that fits, the first task is to create one (a test, a script that exercises the feature, a comparison against a known-good output).
- A good proving command is cheap to run and unambiguous to read: it prints a few summary lines, writes full logs to a file, and puts each failure on one greppable line (`ERROR <reason>` or the test runner's equivalent). It has a fast focused form for iteration and a full form for the end of the task.
- Prefer checks that run every time over checks that need an agent: type checks, linters, structural tests (for example "no module in `core/` imports from `ui/`"), schema validation, golden files.
- Error messages are instructions for the next agent that hits them. When you add a check, make its failure say what to do.
- A proving command that cannot fail proves nothing. In the plan check, ask of each one: what wrong implementation would still pass this?

## Model choice per task
- mechanical, fully specified, 1-2 files: `opus` (do not go lower unless the user asks)
- multi-file integration, debugging, concurrency, security-sensitive code: `opus`, and the reviewer also `opus`
- architecture decisions, fix rounds 4-5, final verification of risky changes: `fable`

## Harness level
Pick `lite`, `standard` or `full` per SKILL.md section 2 and record it in the ledger. The per-task loop below is the `full` form; at `standard` steps 3 to 5 run once over the batch, and at `lite` they are replaced by your own spot-check. A plan check (by you at `lite`, by a reviewer for large or risky plans), your own spot-check and the goal-backward verification apply at every level.

## Per-task loop
1. Record BASE: `git rev-parse HEAD`.
2. Dispatch implementer (roles.md) with the brief and REPORT FILE path.
3. Review per SKILL.md section 3: spec first, then quality, running the artifact where it can be run.
4. Validate each Critical or Important finding before fixing it. Drop unconfirmed ones with a ruling.
5. Fix loop if needed; every fix gets a scoped re-review.
6. Orchestrator spot-check: read the diff, rerun the proving command.
7. Ledger: `Task N: complete | BASE..HEAD | verified: <command + result>`. Move the implementer's DEFERRED items and failed approaches into the ledger.

## Debugging tasks (systematic, not guess-and-patch)
Brief the implementer to: reproduce first and capture the failing output; form one hypothesis at a time; confirm root cause with evidence before changing code; add a regression test that fails before the fix and passes after. Three failed hypotheses means stop and report, not a fourth random patch.

When many things fail from one unknown cause, bisect against something known to be good: the last passing commit, a reference implementation, or the same input through a trusted tool.

## Recurring findings
If reviewers raise the same kind of issue in two tasks, stop fixing it by hand. Add a lint rule, a structural test or a line in the brief's CONSTRAINTS so it cannot recur, with an error message that says how to fix it.

## Final verification and finish
- Goal-backward verifier (roles.md) on the whole change `git diff <START>..HEAD`: each goal truth exists, is substantive, is wired and has data flowing. It also reports integration bugs between tasks, duplicated logic, dead code and leftover stubs.
- One fix wave, then re-run the full suite yourself and compare with the baseline.
- Report local vs pushed vs CI vs deployed separately. Push, PR, merge or deploy only if the user authorized it.
