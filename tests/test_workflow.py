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
        self.runbook("inventory")
        self.plan = dict(purpose="worker", scope=["worker"], roles={
            "review": dict(provider="ollama", model="fixture", access="packet-only")},
            resources=["git"], journeys=["callback"], budget="offline", gates=[
            dict(id="runtime", action="execute callback", model="review", tools=["tests"], expected="one write")])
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
        (evidence / "sample").write_text("offline fixture receipt")
        report = dict(plan_id=key, candidate=snap["candidate"], findings=[], coverage={
            name:dict(identity=entry, status="reviewed", evidence="evidence/sample")
            for name, entry in snap["files"].items()}, results={"runtime":
            dict(candidate=snap["candidate"],status="pass",environment="fixture",
                 evidence="evidence/sample",observed="one write")})
        self.save("report", report)
        return report

    def test_full_gate_and_stale_worktree(self):
        self.report()
        self.assertTrue(json.loads(self.runbook("verdict"))["ready"])
        (self.repo / "worker.csproj").write_text("<Project>changed</Project>")
        self.assertFalse(json.loads(self.runbook("verdict", expected=1))["ready"])

    def test_requires_real_evidence_and_resolved_findings(self):
        report = self.report()
        report["findings"] = ["open"]
        report["results"]["runtime"]["evidence"] = "../outside"
        self.save("report", report)
        result = json.loads(self.runbook("verdict", expected=1))
        self.assertEqual(len(result["issues"]), 2)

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
