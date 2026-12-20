"""Execute a single approved check. Persist counts and status, never raw runner output."""
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

# Every plan must make an explicit decision on the conditional surfaces.
BASE = {"startup", "tests", "journeys", "source-quality", "security-privacy", "supply-chain", "secrets"}
CONDITIONAL = {"browser-accessibility", "data-recovery", "service-operations", "release-pipeline"}
TRX_NONPASSING_COUNTERS = (
    "failed", "error", "timeout", "aborted", "inconclusive", "passedButRunAborted",
    "notRunnable", "disconnected", "inProgress", "pending",
)


def validate(plan):
    if plan.get("version") != 2:
        raise ValueError("Create and approve a version 2 plan with a control matrix")
    journeys = plan["journeys"]
    if not isinstance(journeys, list) or not all(isinstance(j, str) and j.strip() for j in journeys):
        raise ValueError("List each critical user journey")
    covered_journeys = set()
    covered = set()
    for gate in plan["gates"]:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", gate["id"]):
            raise ValueError("Invalid gate ID")
        control = gate.get("control")
        if not isinstance(control, str) or not control.strip():
            raise ValueError("Gate needs a control")
        covered.add(control)
        if control == "journeys":
            if gate.get("journey") not in journeys:
                raise ValueError("Journey gate must name a planned journey")
            covered_journeys.add(gate["journey"])
        if gate["model"] not in plan["roles"]:
            raise ValueError("Unknown gate role")
        kind = gate.get("kind")
        if kind not in {"command", "suite", "observation"}:
            raise ValueError("Unknown evidence kind")
        if control == "tests" and kind != "suite":
            raise ValueError("Test gates require a counted suite")
        if kind == "observation":
            continue
        argv = gate.get("argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(x, str) and x for x in argv):
            raise ValueError("Command needs approved argv")
        timeout = gate.get("timeout_seconds")
        if type(timeout) is not int or timeout <= 0:
            raise ValueError("Command needs a positive timeout")
        if kind == "suite":
            fmt = gate.get("format")
            if fmt not in {"unittest", "node-tap", "junit", "trx"}:
                raise ValueError("Unknown suite format")
            if fmt in {"junit", "trx"} and not any("{" + fmt + "}" in a for a in argv):
                raise ValueError("XML suite needs its approved {junit}/{trx} report placeholder")
            for key in ("min_passed", "max_skipped"):
                if type(gate.get(key)) is not int or gate[key] < int(key == "min_passed"):
                    raise ValueError("Suite needs explicit " + key)
    if set(journeys) != covered_journeys:
        raise ValueError("Every planned journey needs a gate")
    omitted = plan.get("inapplicable", {})
    if not isinstance(omitted, dict) or not all(isinstance(v, str) and v.strip() for v in omitted.values()):
        raise ValueError("Document why each inapplicable control is outside the product")
    if (set(omitted) - CONDITIONAL) or (set(omitted) & covered):
        raise ValueError("Invalid or conflicting control exclusions")
    missing = (BASE | CONDITIONAL) - covered - set(omitted)
    if missing:
        raise ValueError("Missing controls: " + ", ".join(sorted(missing)))


def output_tail(output):
    output.seek(0, 2)
    output.seek(max(0, output.tell() - 16384))
    return output.read().decode(errors="replace").replace("\r\n", "\n").strip()


def suite_counts(gate, output, junit):
    if gate["format"] == "node-tap":
        summary = re.search(
            r"^1\.\.[0-9]+\n# tests ([0-9]+)\n# suites [0-9]+\n"
            r"# pass ([0-9]+)\n# fail ([0-9]+)\n# cancelled ([0-9]+)\n"
            r"# skipped ([0-9]+)\n# todo ([0-9]+)\n# duration_ms [0-9]+(?:\.[0-9]+)?\Z",
            output_tail(output),
            re.M,
        )
        if not summary:
            raise ValueError("Missing final Node.js TAP summary")
        total, passed, failed, cancelled, skipped, todo = map(int, summary.groups())
        if failed or cancelled or passed + skipped + todo != total:
            raise ValueError("Node.js TAP contains failures, cancellations or inconsistent counts")
        return passed, skipped + todo
    if gate["format"] == "unittest":
        tail = output_tail(output)
        summary = re.search(r"^Ran (\d+) tests? in [^\n]+\n\s*OK(?: \(([^)]+)\))?\Z", tail, re.M)
        if not summary:
            raise ValueError("Missing final unittest summary")
        skipped = 0
        for item in filter(None, (summary[2] or "").split(", ")):
            match = re.fullmatch(r"(?:skipped|expected failures)=(\d+)", item)
            if not match:
                raise ValueError("Unknown non-passing test outcome")
            skipped += int(match[1])
        return int(summary[1]) - skipped, skipped
    if junit.is_symlink() or not junit.is_file() or junit.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Missing or oversized JUnit report")
    root = ET.parse(junit).getroot()
    if gate["format"] == "trx":
        ns = {"t": "http://microsoft.com/schemas/VisualStudio/TeamTest/2010"}
        counters = root.find("t:ResultSummary/t:Counters", ns)
        if counters is None or root.find("t:ResultSummary", ns).get("outcome") not in {"Completed", "Passed"}:
            raise ValueError("Missing or unsuccessful TRX summary")
        passed = int(counters.attrib["passed"])
        skipped = int(counters.get("notExecuted", 0))
        if (passed < 0 or skipped < 0 or passed + skipped != int(counters.attrib["total"])
                or any(int(counters.get(field, 0)) != 0 for field in TRX_NONPASSING_COUNTERS)):
            raise ValueError("TRX contains nonpassing results")
        return passed, skipped
    if root.tag not in {"testsuite", "testsuites"}:
        raise ValueError("Unknown JUnit root")
    for suite in root.iter():
        if suite.tag not in {"testsuite", "testsuites"}:
            continue
        cases = list(suite.iter("testcase"))
        skipped = sum(case.find("skipped") is not None for case in cases)
        if int(suite.get("errors", 0)) or int(suite.get("failures", 0)):
            raise ValueError("JUnit reported failures")
        if int(suite.get("tests", len(cases))) != len(cases) or int(suite.get("skipped", skipped)) != skipped:
            raise ValueError("JUnit aggregate contradicts testcase records")
    cases = list(root.iter("testcase"))
    if any(case.find(tag) is not None for case in cases for tag in ("error", "failure", "flakyFailure", "rerunFailure", "flakyError", "rerunError")):
        raise ValueError("JUnit reported failing or retried cases")
    skipped = sum(case.find("skipped") is not None for case in cases)
    return len(cases) - skipped, skipped


def execute(repo, gate):
    result = {"status": "fail"}
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as output:
        junit = Path(tmp) / "results.xml"
        argv = [arg.replace("{junit}", str(junit)).replace("{trx}", str(junit)) for arg in gate["argv"]]
        try:
            proc = subprocess.run(argv, cwd=repo, stdin=subprocess.DEVNULL, stdout=output,
                                  stderr=subprocess.STDOUT, timeout=gate["timeout_seconds"])
            result["exit_code"] = proc.returncode
            if proc.returncode:
                result["reason"] = "nonzero exit"
                return result
            if gate["kind"] == "suite":
                passed, skipped = suite_counts(gate, output, junit)
                result.update(passed=passed, skipped=skipped)
                if passed < gate["min_passed"] or skipped > gate["max_skipped"]:
                    result["reason"] = "test counts outside approved thresholds"
                    return result
            result["status"] = "pass"
        except subprocess.TimeoutExpired:
            result["reason"] = "timed out"
        except (OSError, ValueError, KeyError, ET.ParseError) as exc:
            result["reason"] = "runner or report unavailable: " + type(exc).__name__
    return result
