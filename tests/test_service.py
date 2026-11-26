"""Offline cross-runtime smoke test through Node's native JUnit reporter."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "skills/finalize/references/example-plan.json"
RUNBOOK = ROOT / "skills/finalize/scripts/runbook.py"

SERVICE = """import http from 'node:http';
export const items = [];
export const server = http.createServer((request, response) => {
  if (request.method === 'POST') {
    /* persist item */
    response.writeHead(201).end();
  } else {
    response.end(JSON.stringify(items));
  }
});
"""

TEST = """import test from 'node:test';
import assert from 'node:assert/strict';
import { server } from './service.mjs';
test('a successful creation appears in a subsequent list', async () => {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const url = 'http://127.0.0.1:' + server.address().port;
    assert.equal((await fetch(url, {method: 'POST'})).status, 201);
    assert.deepEqual(await (await fetch(url)).json(), ['item']);
  } finally {
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  }
});
"""


@unittest.skipUnless(shutil.which("node"), "optional Node.js runtime")
class ServiceSmoke(unittest.TestCase):
    def test_http_success_with_missing_side_effect_then_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, state = Path(tmp) / "service", Path(tmp) / "state"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "service.mjs").write_text(SERVICE)
            (repo / "service.test.mjs").write_text(TEST)
            def call(command, *args, expected=0):
                proc = subprocess.run([sys.executable, str(RUNBOOK), command, "--repo", str(repo),
                                       "--state", str(state), *args], text=True, capture_output=True)
                self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
                return proc.stdout.strip()
            call("inventory")
            plan = json.loads(MODEL.read_text())
            suite = next(g for g in plan["gates"] if g["control"] == "tests")
            suite.update(format="junit", argv=["node", "--test", "--test-reporter=junit",
                         "--test-reporter-destination={junit}", "service.test.mjs"], min_passed=1)
            (state / "plan.json").write_text(json.dumps(plan))
            call("approve", "--plan-id", call("seal"))
            self.assertEqual(json.loads(call("record", "--gate", "tests", expected=1))["status"], "fail")
            (repo / "service.mjs").write_text(SERVICE.replace("/* persist item */", "items.push('item');"))
            result = json.loads(call("record", "--gate", "tests"))
            self.assertEqual((result["passed"], result["skipped"]), (1, 0))
