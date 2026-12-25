# Controller protocol, version 2

Use Python 3.11+ and Git. Keep a fresh private state directory outside the target checkout. Run a single controller per directory. Use the same directory to resume. All subcommands take `--repo PATH --state DIR`. See [a complete CLI example plan](example-plan.json) and the [release control matrix](production.md). Adapt the gates, resource permissions, commands, expected outcomes, model IDs, evidence sources and budget to the actual product before sealing.

1. `inventory` writes inventory.json for tracked and visible untracked paths. The candidate binds HEAD, the staged Git entries, and the working files' paths, bytes and modes. Stage the intended changes before collecting final evidence if you plan to commit from the index. If staged and working versions differ, reconcile them before testing the code you intend to commit. Staging changes invalidates earlier candidate evidence even when the working files stay the same. Refresh inventory and rerun candidate-bound checks when upgrading from a version that did not include the index. Deleted paths, symbolic links and nested repository content have distinct identities. Ignored files, runtime environments, container images and external systems need their own evidence.
2. Write plan.json with version 2. Each gate has a unique slug id, one control, kind, meaningful action, approved role key in model, tools and expected result. Include separate gates for each critical journey and set the journey field to the exact planned journey string. Every core control requires a gate. Conditional controls require a gate or a reason in inapplicable. Add further gates as needed. Record fallback, costs, environment, data destinations and permissions in the plan. Old audit directories need a new plan and fresh evidence for version 2.
3. Run `seal`, display the plan ID and wait for explicit approval. Run `approve --plan-id ID` once the user confirms. Run `authorize` before action. Approval binds the plan, repository and initial candidate. Repairs may change the candidate under that plan. Reseal and seek approval for a material change to the plan.
4. Run the approved commands and collect the evidence below. Store the closed-findings history and sanitized diagnostic notes separately. Refresh the inventory after repairs. Rerun gates on the final candidate.
5. Write report.json and run `verdict`. Exit zero with ready=true means the recorded scope passed. Exit nonzero or malformed state blocks release. After plan authorization, a missing, unreadable, malformed or plan-mismatched report returns exit code 1 with `ready: false` and a diagnostic in the JSON `issues` array. The controller inspects the underlying tests, scanner reports, sources and observations before delivering a verdict.

## Local commands and test receipts

Use `record --gate GATE` for kind command or suite. Set argv to the exact argument vector and timeout_seconds to a positive integer. Commands run from the repo root. Declare any adapter, shell script or workspace selection explicitly and review its contents. Keep generated files in an ignored build directory or outside the checkout. Run untrusted project commands in a disposable sandbox with scoped environment, no production credentials and suitable resource limits. The helper inherits the caller's permissions. Host isolation must also terminate any descendants left by a runner.

A command receipt records the actual exit code. Configure scanners to fail at the approved finding threshold, or add an observation gate that inspects the machine report. Some scanners exit zero after successfully producing a list of findings. A counted suite also needs format, min_passed (at least one) and max_skipped. Fix missing tests or adapters during the repair phase. Review lowered thresholds as a plan change. Count changes alone cannot prove a particular required test ran.

| Format | Example argument vector | What is checked |
| --- | --- | --- |
| unittest | `["python","-B","-m","unittest","discover","-s","tests"]` | English stdlib final summary, executed and skipped counts. Expected failures consume the skipped allowance. |
| node-tap | `["node","--test","--test-reporter=tap"]` | Built-in Node.js TAP final summary. Skipped and TODO cases consume the skipped allowance. Failures, cancellations or inconsistent totals block the gate. Use this with the built-in test runner and keep coverage output out of this gate. |
| junit | `["python","-m","pytest","--junitxml={junit}"]` | Fresh JUnit XML, case outcomes, consistency with declared totals and skip allowance. Use the native adapter for Jest, Go or other runners. |
| trx | `["dotnet","test","App.Tests.csproj","--logger","trx;LogFileName={trx}"]` | Fresh single-run TRX summary with consistent pass and skip counts. Failed, aborted or incomplete outcomes block the gate even when the totals agree. Use a separate gate per project/target framework so one output cannot overwrite another. |

Node can count a file that declares no test cases as a passing file. Use a known test command and set the minimum from its intended cases. Inspect case names separately when individual tests are required.

The controller supplies the temporary report path. Default runner output stays in temporary storage. A receipt persists plan ID, gate, candidate, status, exit code when available, and counts for parsed zero-exit suites. Each attempt replaces that gate's latest receipt, including a failure or interruption. Keep redacted diagnostic evidence from the native runner or CI to troubleshoot a failure. For remote suites use a reviewed, approved adapter that verifies candidate/artifact identity and copies the genuine machine report to the supplied path. An unsupported format or inaccessible required suite blocks the verdict.

## Source coverage and report

Write read records as JSON under STATE/evidence. One record can cover multiple files. Each entry needs the exact identity from inventory, the role, a substantive note and contiguous inclusive ranges covering all lines for text. An empty text file uses an empty range list. Record an appropriate inspection for non-text content, or give the plan an exact path and exclusion rationale. Example read-record fragment:

```json
{"reads":{"src/total.py":{"identity":{"kind":"text","sha":"<from inventory>","mode":420,"lines":35},"role":"reviewer","ranges":[[1,20],[21,35]],"notes":"Traced currency rounding and caller handling for zero quantities."}}}
```

Write report.json with plan_id, candidate, findings, coverage and results. List all unresolved and untriaged findings. For each path use `{"identity": <exact inventory entry>, "status":"reviewed","evidence":"evidence/reads.json"}`. A deleted path uses deleted. An approved exact exclusion uses excluded. Keep all evidence below the private evidence directory.

Every results[gate_id] needs status, candidate, environment, observed, evidence (relative path) and sha256 (SHA-256 of those exact evidence bytes). For a recorded command, use the evidence path and digest printed by record. For kind observation, persist a separate sanitized JSON receipt containing plan_id, candidate, gate, observed (the same text as the result), and source (a retrievable artifact, run ID, location or inspection record). Describe the actual outcome and connect it to the named expectation. Keep a verified sanitized extract when an external source may expire.

The verifier checks consistency. A trusted controller and truthful upstream reports are prerequisites. The helper cannot authenticate consent, detect fabricated evidence by a writer with state access, or determine that an assertion captures the right business rule.
