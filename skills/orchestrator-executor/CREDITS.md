# Credits

This skill is original text. Its methods are adapted from the sources below. No code or prose was copied from them.

## Orchestration and coding

- **obra/superpowers** (Jesse Vincent, MIT): subagent-driven development with a fresh implementer per task, two-stage review (spec compliance, then quality), implementer statuses, a fix loop with model escalation, a ledger with rulings. https://github.com/obra/superpowers
- **Anthropic Engineering**: the orchestrator-worker pattern and the token cost of multi-agent runs ("How we built our multi-agent research system"); agreeing what "done" means before work starts, evaluators that run the artifact, guarding against lenient evaluators, and scaling harness weight to task difficulty ("Harness design for long-running application development"); baseline checks at session start and acceptance tests that may not be edited ("Effective harnesses for long-running agents"); proving-command output hygiene, a failed-approaches record and bisecting against a known-good reference ("Building a C compiler with parallel Claudes"). https://www.anthropic.com/engineering
- **anthropics/claude-plugins-official** (code-review, feature-dev, pr-review-toolkit): validating each review finding with a fresh agent before acting on it, a do-not-flag list, angled explorers that return key-file lists, a dedicated silent-failure check. https://github.com/anthropics/claude-plugins-official
- **GSD** (MIT): goal-backward verification (exists, substantive, wired, data flows), a capped plan-check loop, executor deviation rules and a deferred-items list. https://github.com/open-gsd/gsd-core
- **github/spec-kit** (MIT): requirement-to-task coverage analysis before implementation, and a small batched clarification step with recommended answers. https://github.com/github/spec-kit
- **HumanLayer, Advanced Context Engineering for Coding Agents**: a research note before the plan, and spending review effort on research and plan first. https://github.com/humanlayer/advanced-context-engineering-for-coding-agents
- **Cursor** ("Scaling agents", "Self-driving codebases"): handoffs that carry deviations and findings, a state block that is rewritten instead of appended, constraints and concrete numbers in briefs. https://cursor.com/blog
- **OpenAI, "Harness engineering"**: turning recurring review findings into lint rules or structural tests. https://openai.com/index/harness-engineering/
- **wshobson/agents** and **VoltAgent/awesome-claude-code-subagents** (MIT): explicit per-agent model tiers. https://github.com/wshobson/agents , https://github.com/VoltAgent/awesome-claude-code-subagents

## Security

- **trailofbits/skills** (Trail of Bits, CC-BY-SA-4.0): audit-context-building (understanding before verdicts, unenforced assumptions), fp-check (claim restatement, standard/deep routing, binary verdicts, devil's-advocate severity), variant-analysis, post-patch validation. https://github.com/trailofbits/skills
- **Google Project Zero, "Project Naptime" and "From Naptime to Big Sleep"**: success decided by an automatic oracle rather than the agent's claim, an explicit give-up exit, independent attempts, and hunting for unfixed relatives of a recent fix. https://projectzero.google
- **Anthropic Frontier Red Team** write-ups: ranking files before hunting, one hunter per file, a separate "real and interesting" gate, and git-history, dangerous-API and size-assumption tactics. https://www.anthropic.com/research
- **Theori, RoboDuck (AIxCC)**: cheap triage before expensive verification, shared input-builder scaffolding, cancelling parallel attempts on first verified success, a dedup order. https://theori.io/blog/aixcc-and-roboduck-63447
- **Team Atlanta, Atlantis (AIxCC)**: no patch without a reproducer, rejecting patches that only suppress the symptom, a functional-test oracle next to the reproducer, and not filtering code by its name. https://team-atlanta.github.io/blog/post-afc
- **XBOW**: validators per bug class (for example a browser observing the payload execute) and confirming scope with a human. https://xbow.com/blog/top-1-how-xbow-did-it
- **PentestGPT** (Deng et al.): state kept as a task tree with leaf-only updates and next-step selection across all open leaves. https://arxiv.org/abs/2308.06782
- **D-CIPHER** and **EnIGMA** (NYU and collaborators): per-role step budgets with a forced summary, matching executor strength to the planner, rejecting invented tool output, summarizing long output. https://arxiv.org/abs/2502.10931 , https://arxiv.org/abs/2409.16165
- **anthropics/claude-code-security-review** (MIT): hard exclusions before deeper checks and a mandatory exploit scenario per finding. https://github.com/anthropics/claude-code-security-review
- **Semgrep Assistant**: dismissals need stronger evidence than keeps, and stored triage precedents. https://semgrep.dev/blog

If you redistribute this skill, keep this attribution; some ideas came from a CC-BY-SA-4.0 source.
