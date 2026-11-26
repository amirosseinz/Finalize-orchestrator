# Turning a prototype into a release candidate

Start at the interface a user actually runs. Write down the intended outcome from product docs, examples, a contract, or the owner's requirement. Keep that expectation separate from what the implementation currently does. Where intent is unknown, preserve observable behavior with a characterization test and flag the decision. A passing test that encodes the wrong rule is still a defect.

## Repair order

1. Reproduce installation and startup in a fresh isolated environment with synthetic configuration. Identify runtime versions, lockfiles, missing setup, accidental dependence on a developer machine and the command that ships. Check package identity and upstream ownership before adding dependencies. Establish the smallest failing product journey. If the repository has no tests, build a minimal real-entrypoint suite under the approved plan.
2. First address data loss, cross-account reads/writes, exposed credentials, incorrect high-impact outcomes and broken startup. Use a scoped fix and a regression. If a real credential was committed, redact findings, report exposure and require owner-managed rotation and evidence of invalidation. Removing the string only fixes the checkout.
3. Restore behavior through real interfaces. Exercise existing data, empty states, timeouts, retries and half-completed operations. Verify the durable side effect where it matters. Verify the package or image users actually run from a clean install.
4. Improve code where there is a named fault or demonstrable maintenance cost. For each change give a real caller, failure mode or two independent reasons the code changes. Use the simplest fix the project's idioms support. Preserve public APIs, settings and persisted data unless the approved requirement changes them.
5. Rerun the full approved suite and independent review on the same candidate. Compare test names/counts and skipped, disabled, retried or quarantined cases to the baseline. A fresh drop in coverage, newly suppressed rule, easier assertion or mock replacing a real boundary needs a documented explanation. Set the passed-count floor from the baseline plus required regressions. Keep individual critical cases required even if the total increases.

## Clean code and SOLID in a review

| Question | Evidence and typical repair |
| --- | --- |
| Does one module mix unrelated reasons to change? | Trace a price-rule change and a storage change. If both require modifying the same fragile function, separate the calculation from persistence and cover their contract. |
| Do variations and replacements preserve behavior? | Run the same contract against supported implementations. Check errors, ordering, cancellation and side effects. Introduce an extension point when there are actual variants. |
| Must clients depend on methods they cannot use? | Inspect real callers, unused interface members and placeholder implementations. Narrow the contract at the affected boundary. |
| Can the consequential logic be exercised independently? | Move network, time or filesystem access behind a boundary where it enables deterministic tests. Keep direct calls where they remain clear. |
| Can a maintainer follow the failure? | Fix ambiguous units, swallowed exceptions, conflicting defaults, dead pathways and duplicated business rules. Remove abstractions that hide simple behavior. Prefer project conventions for names and formatting. |

## Release control matrix

Give each applicable service or package its own gates when the artifact, environment, owner or risks differ. For standards-based checks record the standard/version, applicable requirement IDs, outcome and evidence. An inability to access a required environment is a blocker.

| Control | Minimum evidence to plan |
| --- | --- |
| startup | Fresh build, install or load from the shipped entrypoint. Record the resolved toolchain, artifact and effective configuration. Libraries need a consumer smoke test. |
| tests | Counted product tests with an approved minimum passed and maximum skipped. Trace critical assertions to production behavior. Record a failing-before/passing-after regression where practical. For a consequential rule with weak tests, a controlled logic change on a disposable copy should make the relevant test fail. |
| journeys | One gate per critical outcome. Use the real UI, public API, CLI, worker or consumer. Capture an observable result at the correct boundary plus important denial/failure paths. Account for duplicate deliveries and partial writes. |
| source-quality | Direct source coverage and an independent review of correctness, dependencies, complexity, interfaces, error handling and tests. Record findings by consequence. |
| security-privacy | Identify assets, identities, tenants, data flows and sensitive sinks. Check applicable OWASP ASVS controls for web/API or MASVS for mobile. Verify authorization using normal synthetic accounts, secure defaults, session handling, minimal permissions, retention and redaction. Apply native static analysis for the detected language. |
| supply-chain | Inventory runtime/build dependencies and resolved versions, validate locks and package origin, inspect known advisories, tool/database freshness, CI permissions and provenance. Verify what the scanner actually covered. A repo with no third-party packages still has a runtime/toolchain. |
| secrets | Inspect current source/config, deployment manifests, generated bundles and relevant history with redacted output. Trace log and error sinks using harmless markers when applicable. Bind findings to paths without collecting live secret values. |
| browser-accessibility | Walk the critical paths as a keyboard user and at target viewport sizes. Check focus, errors, accessible names, browser console, requests and storage. Pair axe and applicable WCAG criteria with manual checks. Mobile apps need the corresponding native interface checks. |
| data-recovery | Exercise a versioned migration on representative existing data, old/new client compatibility, retries, integrity checks and restoration from backup in an approved disposable environment. Record recovery time and loss against agreed objectives. |
| service-operations | Verify health/readiness, timeouts, concurrency, graceful shutdown, latency/error budgets, traceable logs, alert delivery, capacity and recovery. Provide positive telemetry evidence before claiming a sensitive marker was absent. |
| release-pipeline | Identify required CI jobs, artifact identity, rollout/rollback triggers and who can execute them. Rehearse the deployable artifact in approved staging. Dirty worktree evidence needs an explicit mapping to the built artifact. |

Extend the matrix for the domain. An LLM application may need representative evals, tool permissions, privacy, cost ceilings, timeout and human fallback. A payment system may need currency precision, idempotent payment callbacks and reconciliation. A mobile release may need device-specific behavior, offline transitions, permissions and upgrade tests with existing data. Record regulatory obligations requiring a qualified owner as external signoffs.

## User-facing verdict

Lead with READY or BLOCKED, the candidate and the environment. Summarize what was broken, what changed and the observed user outcome. Show actual passed/skipped counts, scans and their scope, unresolved findings, exclusions and residual risks. Separate locally executed receipts, CI evidence and reviewer judgment. List each blocker with the missing evidence or owner action. READY qualifies this candidate for the approved scope. Offer the commit or PR choice only after the verdict is green. Deployment remains a separate owner action.
