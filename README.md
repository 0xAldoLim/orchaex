# orchaex

An orchestrator / executor workflow for coding agents. One session plans and verifies; fresh subagents do the work one task at a time; nothing counts as done until it has been reviewed and checked against real evidence.

It is built for Claude Code and ships as a skill plus three agent definitions. The skill is plain Markdown, so the procedure can also be used as instructions for other agent tools.

orchaex is meant for work that is large enough to go wrong: multi-file changes, multi-step builds, security audits, CTF and reverse-engineering campaigns. For questions and quick edits it stays out of the way.

## How it works

```
                     orchestrator (main session)
                               |
   baseline -> plan -> plan check -> dispatch -> review -> validate -> fix -> verify
                                        |           |          |
                                    executor     reviewer   reviewer
                                  (one task)   (spec, then  (is the
                                               quality)     finding real?)
                               |
                 goal-backward verification -> report
```

1. **Gate.** The orchestrator only takes over when the work spans 3 or more files, has 3 or more dependent steps, is a security or CTF campaign, or splits into parallel tasks. Everything else is answered directly.
2. **Baseline and plan.** It records the state of the test suite before touching anything, then writes tasks with a writable scope, acceptance criteria and a proving command each, plus a short list of things that must be observably true when the whole goal is met.
3. **Plan check.** Every requirement must map to a task and a command that can fail. Acceptance criteria are frozen once a task is dispatched; no one edits a test to make it pass.
4. **Execute.** Each task goes to a fresh `executor` with a self-contained brief. It reports one of four statuses (done, done with concerns, needs context, blocked) along with any deviations and pre-existing issues it noticed.
5. **Review.** A separate `reviewer` checks spec compliance first, then quality, running the result where it can be run. Each finding is confirmed against the code before a fix is dispatched.
6. **Fix loop.** Up to three rounds on the same model, two more on a stronger one, then the issue is parked with a written ruling or raised with you.
7. **Verify.** The orchestrator reads the real diff and reruns the proving command itself. A final verifier starts from the assumption that the goal was not met and checks that each piece exists, is not a stub, is wired in and has real data flowing through it.

The loop comes in three weights. `lite` keeps the plan, the executors and the final verification and drops the reviews; `standard` adds an independent plan check, a review over the batch, finding validation and a fix loop; `full` reviews every task. The orchestrator picks the lightest level that fits the work, and verification is never the part that gets cut.

State lives in a ledger file (`.orchestrator/<run>/progress.md`), so a later session can resume a run without redoing work.

### Security work

The security playbook adds a pipeline for audits, vulnerability research, CTFs, reverse engineering and DFIR inside an authorized scope:

- a scope gate confirmed by you before any active step
- context building with read-only explorers before any verdicts
- ranking files by bug likelihood, then one hunter per file
- cheap triage and deduplication before expensive verification
- a refuter whose job is to prove each finding false
- an evidence standard: a finding is `EXECUTED` only when an oracle observed it (a sanitizer trace, a canary value, a payload seen executing, a flag accepted), otherwise it is labelled `REASONED-ONLY`
- variant analysis, and patches that must remove the root cause and pass both the reproducer and the functional tests
- for CTFs, a hypothesis tree, one solver per hypothesis with a step budget, and escalation on evidence of a stall

## What is in the repo

| Path | Purpose |
|---|---|
| `skills/orchestrator-executor/SKILL.md` | The procedure: gate, roles, harness levels, loop, stop conditions |
| `skills/orchestrator-executor/references/roles.md` | Brief templates for every role |
| `skills/orchestrator-executor/references/coding-playbook.md` | Planning, proving commands, review depth, debugging |
| `skills/orchestrator-executor/references/security-playbook.md` | Audit, CTF, RE and DFIR pipeline |
| `skills/orchestrator-executor/references/context.md` | What goes into briefs, notes and the orchestrator's own context |
| `skills/orchestrator-executor/references/ledger.md` | Ledger format and resume rules |
| `agents/executor.md` | Implementer subagent |
| `agents/reviewer.md` | Read-only reviewer, validator, verifier and refuter |
| `agents/orchestrator.md` | Optional main-session agent |
| `workflows/orchaex-run.js` | The same loop as a workflow script with fixed control flow |
| `evals/` | Harness for comparing a single session against the orchestrated loop on your own tasks |
| `docs/` | Guides: [evals](docs/EVALS.md), [workflow script](docs/WORKFLOW.md), [unattended runs](docs/BACKGROUND.md), [CLAUDE.md snippet](docs/claude-md-snippet.md) |

## Install (Claude Code)

Clone the repo, then copy the skill and agents into your Claude Code config. This installs for all projects; to install for one project, copy into that project's `.claude/` folder instead.

macOS and Linux:

```bash
git clone https://github.com/0xAldoLim/orchaex.git
mkdir -p ~/.claude/skills ~/.claude/agents
cp -r orchaex/skills/orchestrator-executor ~/.claude/skills/
cp orchaex/agents/*.md ~/.claude/agents/
```

Windows (PowerShell):

```powershell
git clone https://github.com/0xAldoLim/orchaex.git
New-Item -ItemType Directory -Force "$HOME\.claude\skills", "$HOME\.claude\agents" | Out-Null
Copy-Item -Recurse -Force orchaex\skills\orchestrator-executor "$HOME\.claude\skills\"
Copy-Item -Force orchaex\agents\*.md "$HOME\.claude\agents\"
```

## Use

- **On demand.** Type `/orchestrator-executor` followed by the task, or ask the session to orchestrate it.
- **Automatically.** Add the section in [docs/claude-md-snippet.md](docs/claude-md-snippet.md) to your `CLAUDE.md`. New sessions then switch into orchestrator mode for complex work and answer everything else directly.
- **As the main agent.** From a terminal, `claude --agent orchestrator` starts a session that runs as the orchestrator.

## Beyond the prompt-driven loop

Role-based delegation is one part of getting reliable work out of agents. The repo also covers the parts around it:

- **Verification first.** The coding playbook treats tests, linters and other checks the agent can run as the main quality mechanism, and reviewers as the backstop. A task with no proving command gets one before any implementation.
- **Context.** [context.md](skills/orchestrator-executor/references/context.md) sets out what belongs in a brief, what comes back, and how to keep the orchestrator's own context small.
- **Orchestration in code.** [workflows/orchaex-run.js](workflows/orchaex-run.js) runs the loop as a script, so the order of steps and the stopping rules do not depend on a model's judgment. See [docs/WORKFLOW.md](docs/WORKFLOW.md).
- **Unattended runs.** [docs/BACKGROUND.md](docs/BACKGROUND.md) describes running in separate worktrees and reviewing the result as a branch.
- **Evals.** [evals/](evals) measures pass rate, time and cost for a single session against the orchestrated loop on tasks you supply, so the decision to use the heavier process rests on results. See [docs/EVALS.md](docs/EVALS.md).

## Models

The agent files use Claude Code model aliases: `opus` for the executor and reviewer, `fable` for the orchestrator agent and for escalation. Change the `model:` line in each file to suit your plan. Two things are worth keeping whatever you choose: set the model explicitly for every subagent, and do not pair a strong planner with a much weaker executor, since the executor does most of the work.

The main session orchestrates on whatever model it is running; a session cannot change its own model.

## Cost

Multi-agent runs use many times the tokens of a single session. Each subagent starts cold and re-reads what it needs, and every task is reviewed. The gate and the harness levels exist to keep that spend on work where a wrong result is expensive. If most of your tasks are small, you do not need this, and the eval harness will tell you where the line is for your own work.

## Other agent tools

The skill is Markdown with no tool-specific code. In a tool without Claude Code skills, point the agent at `SKILL.md` and the `references/` folder from its instructions file (for example `AGENTS.md`), and map the roles onto whatever subagent or task mechanism the tool has. The agent definitions in `agents/` use Claude Code frontmatter and will need adapting.

## Responsible use

The security playbook is for authorized testing: your own code, engagements with written scope, CTF challenge instances and research on software you are permitted to test. It requires the scope to be stated and confirmed before any active step and treats anything outside it as a hard stop.

## Credits

The methods are adapted from published work on agent harnesses and security automation, including obra/superpowers, Trail of Bits skills, Anthropic engineering posts, GSD, spec-kit, Project Zero's Naptime and Big Sleep, and the AIxCC finalist write-ups. The full list with links is in [CREDITS.md](skills/orchestrator-executor/CREDITS.md).

## License

MIT. See [LICENSE](LICENSE).
