# Finalize

A host-driven production-readiness skill for Claude Code and Codex. It inventories a repository and its documentation, discovers accessible models and integrations, and presents a project-specific audit plan. Review and repair start after the user approves that plan. Commit and PR creation require a separate choice after verification.

## Use

After installation, open the app's Git checkout in your coding agent and call **`$finalize`** in Codex or **`/finalize:finalize`** in the Claude Code plugin. Python 3.11+, Git and an agent with local command access are required.

| Host | Install once |
| --- | --- |
| Claude Code | Run `claude plugin marketplace add amirosseinz/Finalize-orchestrator` followed by `claude plugin install finalize@amirosseinz-finalize`. A local clone also works with `claude --plugin-dir /absolute/path/to/Finalize-orchestrator`. |
| Codex | Clone this repository and copy its complete `skills/finalize` directory to `~/.agents/skills/finalize` for your projects, or to `.agents/skills/finalize` inside one checkout. Start a new session. |

The first response identifies the product, critical journeys, available models, checks, environments and missing access. Approve the plan once to start review and repair. The final response shows what changed, tests executed and skipped, outstanding risks and the candidate reviewed. Missing required staging access gives BLOCKED, even if the local tests passed. A green run offers a separate commit or PR decision.

## Integrations

The [tool catalog](skills/finalize/references/catalog.md) and [machine-readable registry](skills/finalize/references/integrations.json) cover source graphs, documentation, reviewers, defensive analysis, browser QA, infrastructure, CI, monitoring and release procedures. The host resolves selected entries to installed tools and authorized services. Optional third-party packages and accounts are supplied by the operator. No credentials belong in this repository.

[Model routing](skills/finalize/references/models.md) covers native host roles, Claude/Codex CLI, Ollama and explicit OpenAI-compatible endpoints. Resource discovery distinguishes detected software from listed models and working access. Other hosts use their exposed native adapters. Packet-based coders return changes for the controller to apply. Use `resources.py --offline --repo PATH` for discovery without provider calls.

## Release evidence

The [production playbook](skills/finalize/references/production.md) covers recovery of broken builds, regression tests, SOLID and clean code in context, defensive security, dependencies, browser journeys, migrations and operations. The [state protocol](skills/finalize/references/state.md) describes seven mandatory control areas, four conditional areas and a gate per critical journey. The verifier records approved local commands, checks test counts from Python unittest, Node.js TAP, JUnit XML or TRX, and verifies per-file read ranges and evidence identities on the final candidate. Human and model observations remain judgments. Use isolated environments for project commands.

Run `python3 -m unittest discover -s tests -v` from this repository for the offline regression suite.

## Research

Read the [evaluation and design decisions](docs/production-review-research.md) for the original false-ready case, practitioner and research evidence, implemented controls and remaining limits.

[Code graph](https://github.com/DeusData/codebase-memory-mcp) · [Agent skills and MCP packaging](https://developers.openai.com/plugins/build/plugins) · [Claude plugin reference](https://code.claude.com/docs/en/plugins-reference) · [Context7](https://github.com/upstash/context7) · [OWASP ASVS](https://asvs.owasp.org/) · [Google production readiness](https://sre.google/sre-book/evolving-sre-engagement-model/) · [SkillsBench](https://arxiv.org/abs/2602.12670). Provider-specific documentation and specialist sources are linked in the bundled references.
