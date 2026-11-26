# Audit state protocol

Use a separate private state directory per audit, outside the checkout. The controller is the sole writer. All runbook subcommands take `--repo PATH --state DIR`. Copy stdout from `seal` as the plan ID. The approval helper records the host's observation of explicit user consent. It cannot authenticate a human or defend against someone deliberately fabricating an evidence file.

Example plan shape. Replace examples with the actual project and discovered IDs. Include every applicable gate and all serialized details the user approves.

```json
{
  "purpose": "Process accepted callbacks exactly once",
  "scope": ["worker", "integration tests", "deployment"],
  "roles": {
    "reviewer": {"provider":"claude","model":"EXACT-VERIFIED-ID","access":"packet-only"},
    "coder": {"provider":"host","model":"EXACT-HOST-ID","access":"workspace"}
  },
  "resources": {"available":["git"],"missing":["staging token"],"substitutions":[]},
  "journeys":["same accepted callback delivered twice produces one side effect"],
  "budget":{"limit":"as approved","stalled":"stop and report blockers"},
  "exclusions":{},
  "gates":[
    {"id":"duplicate-delivery","action":"run integration contract test","model":"coder","tools":["repo test command"],"expected":"one downstream write"},
    {"id":"final-review","action":"review final candidate","model":"reviewer","tools":["read-only source packet"],"expected":"zero remaining findings"}
  ]
}
```

Run inventory before reading and again after edits. Each inventory records Git HEAD, SHA-256 of each regular file, file mode and special entries. Ignored local/generated data and nested submodule contents need separate runtime checks if in scope. Keep an append-only working log plus sanitized evidence artifacts. Only the final unresolved/untriaged list goes into the report's findings field; retain the closed-findings history alongside it.

Create report.json with plan_id, candidate, findings (empty only after reconciliation), coverage and results. For each current path set coverage[path] to {"identity": EXACT_INVENTORY_ENTRY,"status":"reviewed","evidence":"read record or artifact reference"}. A read record includes file hash, actual ranges, role and notes. Deleted files use status deleted. Exclusions use status excluded and must match approved exclusions. Each results[gate_id] needs status, candidate, evidence, environment and observed outcome. Use fail or blocked when appropriate. Mark a genuinely inapplicable control in the plan with rationale before approval and keep it out of required gates. Never remove a failing gate to turn the report green.

Store nonempty sanitized evidence files inside STATE/evidence/. Use paths relative to STATE, e.g. evidence/test-run.txt. For host tool results persist the relevant excerpt and run ID there. The verifier requires these files to exist and rejects paths outside this evidence directory. Verify their contents before signoff. The verdict helper checks declarations and candidate identity; the host executes the tests and determines whether the artifacts support those declarations.
