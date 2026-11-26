# Finalize

A host-driven production-readiness skill for Claude Code and Codex. It inventories a repository and its documentation, discovers accessible models and integrations, and presents a project-specific audit plan. Review and repair start after the user approves that plan. Commit and PR creation require a separate choice after verification.

## Use

Requires Python 3.11+, Git, and an agent host with local file and command access. Clone this repository. In Claude Code, use `claude --plugin-dir /absolute/path/to/Finalize-orchestrator` and invoke `/finalize:finalize`. For Codex, copy the complete `skills/finalize` directory into the target project’s `.agents/skills/` or your personal `~/.agents/skills/`, then invoke `$finalize`. Keep the scripts and references alongside SKILL.md.

Ask the host to use the skill to plan an audit of a specific checkout. It should return a plan ID, what the application does, supporting file paths, role assignments, tool selections, checks, expected results, destinations, missing access and budget. It stops for your approval. Use the same private state directory to resume a run.

## Integrations

The [tool catalog](skills/finalize/references/catalog.md) and [machine-readable registry](skills/finalize/references/integrations.json) cover source graphs, documentation, reviewers, defensive analysis, browser QA, infrastructure, CI, monitoring and release procedures. The host resolves selected entries to installed tools and authorized services. Optional third-party packages and accounts are supplied by the operator. No credentials belong in this repository.

[Model routing](skills/finalize/references/models.md) covers native host roles, Claude/Codex CLI, Ollama and explicit OpenAI-compatible endpoints. Resource discovery distinguishes detected software from listed models and working access. Other hosts use their exposed native adapters. Packet-based coders return changes for the controller to apply. Use `resources.py --offline --repo PATH` for discovery without provider calls.

## Release evidence

The [state protocol](skills/finalize/references/state.md) binds plan approval to a baseline and the final verdict to the content of the checkout. The host reads files, runs commands, verifies evidence and records findings. The verifier checks required gate declarations and local evidence file presence. Its output is conditional on the accuracy of those records. Python helpers run locally with the invoking user's privileges. Run against trusted checkouts in an appropriately isolated environment and use the approved tool permissions.

Run `python3 -m unittest discover -s tests -v` from this repository for the offline regression suite.

## Research

[Code graph](https://github.com/DeusData/codebase-memory-mcp) · [Agent skills and MCP packaging](https://developers.openai.com/plugins/build/plugins) · [Claude plugin reference](https://code.claude.com/docs/en/plugins-reference) · [Context7](https://github.com/upstash/context7) · [OWASP ASVS](https://asvs.owasp.org/) · [Google production readiness](https://sre.google/sre-book/evolving-sre-engagement-model/) · [SkillsBench](https://arxiv.org/abs/2602.12670). Provider-specific documentation and specialist sources are linked in the bundled references.
