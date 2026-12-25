import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/finalize/scripts"


class Workflow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "app"
        self.state = Path(self.tmp.name) / "state"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / "worker.csproj").write_text("<Project/>")
        (self.repo / "invoice.py").write_text("def total(price, qty):\n    return price * qty\n")
        (self.repo / "test_invoice.py").write_text(
            "import unittest\nfrom invoice import total\n"
            "class Invoice(unittest.TestCase):\n"
            "    def test_quantity(self):\n        self.assertEqual(total(4, 3), 12)\n")
        self.runbook("inventory")
        self.plan = dict(version=2, purpose="worker", scope=["worker"], roles={
            "review": dict(provider="ollama", model="fixture", access="packet-only")},
            resources=["git"], journeys=["total multiple units"], budget="offline",
            inapplicable={k: "isolated CLI fixture" for k in (
                "browser-accessibility", "service-operations", "data-recovery", "release-pipeline")}, gates=[])
        for control in ("startup", "journeys", "source-quality", "security-privacy", "secrets", "supply-chain"):
            self.plan["gates"].append(dict(id=control, control=control, kind="observation", action="inspect " + control,
                                    model="review", tools=["offline fixture"], expected="fixture expectation"))
        self.plan["gates"][1]["journey"] = self.plan["journeys"][0]
        self.suite = dict(id="runtime", control="tests", kind="suite", action="exercise invoice calculation",
                          model="review", tools=["unittest"], expected="one or more passing tests, zero skips",
                          argv=[sys.executable, "-B", "-m", "unittest", "discover"], format="unittest",
                          min_passed=1, max_skipped=0, timeout_seconds=10)
        self.plan["gates"].append(self.suite)
        self.save("plan", self.plan)

    def save(self, name, data):
        (self.state / (name + ".json")).write_text(json.dumps(data))

    def invoke(self, script, args, expected=0, packet=None):
        proc = subprocess.run([sys.executable, str(SCRIPTS / script), *args], input=packet,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout.strip()

    def runbook(self, command, *options, expected=0):
        return self.invoke("runbook.py", [command, "--repo", str(self.repo), "--state", str(self.state), *options], expected)

    def approve(self):
        key = self.runbook("seal")
        self.runbook("approve", "--plan-id", key)
        return key

    def report(self):
        key = self.approve()
        snap = json.loads((self.state / "inventory.json").read_text())
        evidence = self.state / "evidence"
        evidence.mkdir()
        reads = {name: dict(identity=entry, role="review", notes="Fixture source inspected",
                            ranges=[[1, entry["lines"]]]) for name, entry in snap["files"].items()}
        (evidence / "reads.json").write_text(json.dumps({"reads": reads}))
        results = {}
        for gate in self.plan["gates"]:
            key_id = gate["id"]
            if gate["kind"] == "suite":
                receipt = json.loads(self.runbook("record", "--gate", key_id))
                ref = receipt["evidence"]
                sha = receipt["sha256"]
            else:
                ref = "evidence/" + key_id + ".json"
                path = self.state / ref
                path.write_text(json.dumps(dict(plan_id=key, candidate=snap["candidate"], gate=key_id,
                                                observed="fixture observation", source="offline unit fixture")))
                sha = hashlib.sha256(path.read_bytes()).hexdigest()
            results[key_id] = dict(candidate=snap["candidate"], status="pass", environment="fixture",
                                   evidence=ref, observed="fixture observation", sha256=sha)
        report = dict(plan_id=key, candidate=snap["candidate"], findings=[], coverage={
            name:dict(identity=entry, status="reviewed", evidence="evidence/reads.json")
            for name, entry in snap["files"].items()}, results=results)
        self.save("report", report)
        return report

    def test_full_gate_and_stale_worktree(self):
        self.report()
        self.assertTrue(json.loads(self.runbook("verdict"))["ready"])
        (self.repo / "worker.csproj").write_text("<Project>changed</Project>")
        self.assertFalse(json.loads(self.runbook("verdict", expected=1))["ready"])

    def test_staging_only_change_invalidates_verdict(self):
        invoice = self.repo / "invoice.py"
        original = invoice.read_bytes()
        stage = ["git", "-C", str(self.repo), "add", "--", invoice.name]
        subprocess.run(stage, check=True)
        self.runbook("inventory")
        self.report()
        self.assertTrue(json.loads(self.runbook("verdict"))["ready"])

        invoice.write_bytes(original + b"\n# Change staged for the next commit.\n")
        subprocess.run(stage, check=True)
        invoice.write_bytes(original)

        verdict = json.loads(self.runbook("verdict", expected=1))
        self.assertFalse(verdict["ready"])
        self.assertIn("stale candidate", verdict["issues"])

    def test_requires_real_evidence_and_resolved_findings(self):
        report = self.report()
        report["findings"] = ["open"]
        report["results"]["runtime"]["evidence"] = "../outside"
        self.save("report", report)
        result = json.loads(self.runbook("verdict", expected=1))
        self.assertEqual(len(result["issues"]), 2)

    def test_mandatory_controls_and_legacy_plan(self):
        self.plan["version"] = 1
        self.save("plan", self.plan)
        self.runbook("seal", expected=1)
        self.plan["version"] = 2
        self.plan["gates"] = [self.suite]
        self.save("plan", self.plan)
        self.runbook("seal", expected=1)

    def test_malformed_gate_receipt_preserves_structured_blocked_verdict(self):
        report = self.report()
        runtime = report["results"]["runtime"]
        path = self.state / runtime["evidence"]
        receipt = json.loads(path.read_bytes())
        report["results"]["secrets"]["evidence"] = "evidence/missing.json"
        for payload in (b"{", b"[]", json.dumps({**receipt, "passed": "1"}).encode()):
            with self.subTest(payload=payload):
                path.write_bytes(payload)
                runtime["sha256"] = hashlib.sha256(payload).hexdigest()
                self.save("report", report)
                verdict = json.loads(self.runbook("verdict", expected=1))
                self.assertFalse(verdict["ready"])
                self.assertEqual(set(verdict["issues"]), {
                    "unverified gate: runtime", "unverified gate: secrets",
                })

    def test_failing_repair_skipped_and_empty_suite(self):
        self.approve()
        product = self.repo / "invoice.py"
        product.write_text("def total(price, qty): return price\n")
        def record(code):
            return json.loads(self.runbook("record", "--gate", "runtime", expected=code))
        self.assertEqual(record(1)["exit_code"], 1)
        product.write_text("def total(price, qty): return price * qty\n")
        self.assertEqual(record(0)["passed"], 1)
        tests = self.repo / "test_invoice.py"
        tests.write_text(tests.read_text().replace("    def test_", "    @unittest.skip('pending')\n    def test_"))
        self.assertEqual(record(1)["skipped"], 1)
        tests.unlink()
        empty = record(1)
        self.assertEqual(empty["status"], "fail")
        self.assertEqual(empty.get("passed", 0), 0)

    def test_coverage_gap_and_changed_artifact_block(self):
        report = self.report()
        path = self.state / "evidence/reads.json"
        data = json.loads(path.read_text())
        data["reads"]["invoice.py"]["ranges"] = [[2, 2]]
        path.write_text(json.dumps(data))
        (self.state / report["results"]["runtime"]["evidence"]).write_text("altered")
        issues = json.loads(self.runbook("verdict", expected=1))["issues"]
        self.assertIn("unreviewed file: invoice.py", issues)
        self.assertIn("unverified gate: runtime", issues)

    def test_malformed_report_sections_still_report_verification_gaps(self):
        report = self.report()
        report["coverage"]["invoice.py"] = None
        report["results"] = []
        self.save("report", report)

        verdict = json.loads(self.runbook("verdict", expected=1))
        self.assertFalse(verdict["ready"])
        self.assertIn("missing or stale coverage: invoice.py", verdict["issues"])
        self.assertIn("unverified gate: runtime", verdict["issues"])
        self.assertIn("unverified gate: secrets", verdict["issues"])

        report["coverage"] = None
        self.save("report", report)
        verdict = json.loads(self.runbook("verdict", expected=1))
        self.assertIn("coverage must be a JSON object", verdict["issues"])
        self.assertIn("results must be a JSON object", verdict["issues"])

    def test_unusable_reports_produce_blocked_json_verdicts(self):
        report = self.report()
        path = self.state / "report.json"
        cases = (
            (None, "report.json is missing"),
            (b'{"note": "private fixture text"', "report.json is not valid JSON"),
            (b"\xff", "report.json is not valid JSON"),
            (b"[]", "report.json must contain a JSON object"),
            (b"null", "report.json must contain a JSON object"),
            (b'{"plan_id": "different"}', "report references a different plan"),
        )
        for payload, issue in cases:
            with self.subTest(issue=issue, payload=payload):
                if payload is None:
                    path.unlink()
                else:
                    path.write_bytes(payload)
                output = self.runbook("verdict", expected=1)
                self.assertEqual(json.loads(output), {
                    "ready": False, "candidate": report["candidate"], "issues": [issue],
                })

        path.unlink()
        path.mkdir()
        unreadable = json.loads(self.runbook("verdict", expected=1))
        self.assertEqual(unreadable, {
            "ready": False, "candidate": report["candidate"], "issues": ["report.json could not be read"],
        })
        path.rmdir()
        self.save("report", report)
        self.assertTrue(json.loads(self.runbook("verdict"))["ready"])

    def test_plan_and_baseline_binding(self):
        key = self.runbook("seal")
        self.runbook("authorize", expected=1)
        self.runbook("approve", "--plan-id", "wrong", expected=1)
        (self.repo / "new.txt").write_text("new")
        self.runbook("approve", "--plan-id", key, expected=1)
        self.approve()
        self.plan["budget"] = "changed"
        self.save("plan", self.plan)
        self.runbook("authorize", expected=1)

    def test_offline_project_discovery(self):
        result = json.loads(self.invoke("resources.py", ["--repo", str(self.repo), "--offline"]))
        self.assertIn("dotnet", result["project_hints"])
        self.assertIn("Roslyn", result["candidates_to_resolve"]["dotnet"])
        self.assertEqual(result["catalogs"], {})

    def test_packet_dispatch_requires_approval_and_calls_exact_model(self):
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                seen.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"message":{"content":"reviewed"}}')
        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.plan["roles"]["review"]["endpoint"] = f"http://127.0.0.1:{server.server_port}"
        self.save("plan", self.plan)
        args = ["--repo", str(self.repo), "--state", str(self.state), "--role", "review"]
        self.runbook("seal")
        self.invoke("dispatch.py", args, expected=1, packet="inspect")
        self.assertEqual(seen, [])
        self.approve()
        self.assertEqual(self.invoke("dispatch.py", args, packet="inspect"), "reviewed")
        self.assertEqual(seen[0][0], "/api/chat")
        self.assertEqual(seen[0][1]["model"], "fixture")
