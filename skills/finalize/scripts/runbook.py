"""Revision-bound evidence and approval checks. Python 3.10+, stdlib only."""
import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import checks


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True).encode()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL)


def snapshot(repo):
    index_sha = digest(git(repo, "ls-files", "--stage", "-z"))
    raw = git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    files = {}
    for name in sorted(set(os.fsdecode(raw).split("\0")) - {""}):
        path = repo / name
        if not path.parent.resolve().is_relative_to(repo):
            files[name] = {"kind": "external-parent"}
            continue
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            files[name] = {"kind": "deleted"}
            continue
        if stat.S_ISLNK(mode):
            files[name] = {"kind": "symlink", "sha": digest(os.fsencode(os.readlink(path)))}
        elif stat.S_ISREG(mode):
            h = hashlib.sha256()
            with path.open("rb") as stream:
                first = stream.read(65536)
                h.update(first)
                line_count = first.count(b"\n")
                last = first[-1:]
                for chunk in iter(lambda: stream.read(1048576), b""):
                    h.update(chunk)
                    line_count += chunk.count(b"\n")
                    last = chunk[-1:]
            files[name] = {"kind": "binary" if b"\0" in first else "text",
                           "sha": h.hexdigest(), "mode": mode & 0o777}
            if files[name]["kind"] == "text":
                files[name]["lines"] = line_count + int(bool(last) and last != b"\n")
        elif path.is_dir() and (path / ".git").exists():
            nested = Path(os.fsdecode(git(path, "rev-parse", "--show-toplevel")).strip()).resolve()
            if nested != path.resolve():
                raise ValueError("Nested repository root mismatch: " + name)
            files[name] = {"kind": "submodule", "candidate": snapshot(path)["candidate"]}
        else:
            files[name] = {"kind": "directory-or-special"}
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "HEAD"],
                          capture_output=True).stdout.decode().strip() or "unborn"
    return {"head": head, "index_sha256": index_sha, "files": files,
            "candidate": digest(canonical([head, index_sha, files]))}


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(value, f, indent=2)
        f.write("\n")
    os.replace(f.name, path)


def required(plan):
    for key in ("purpose", "scope", "roles", "resources", "journeys", "budget"):
        if not plan.get(key):
            raise ValueError("Plan needs " + key)
    gates = plan.get("gates")
    if not isinstance(gates, list) or not gates:
        raise ValueError("Plan needs applicable release gates")
    for gate in gates:
        for field in ("id", "action", "model", "tools", "expected"):
            if not gate.get(field):
                raise ValueError("Gate needs " + field)
    ids = [g["id"] for g in gates]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate gate")
    checks.validate(plan)
    return ids


def artifact(state, ref):
    if not isinstance(ref, str) or not ref:
        return False
    base = (state / "evidence").resolve()
    path = (state / ref).resolve()
    return base.is_relative_to(state) and path.is_relative_to(base) and path.is_file() and path.stat().st_size > 0


def read_record_matches(state, row, name, entry, reviews):
    if not artifact(state, row.get("evidence")):
        return False
    try:
        ref = row["evidence"]
        if ref not in reviews:
            reviews[ref] = read(state / ref)["reads"]
        record = reviews[ref][name]
        if record["identity"] != entry or not record["notes"].strip() or not record["role"].strip():
            return False
        if entry["kind"] != "text":
            return True
        cursor = 1
        for start, end in record["ranges"]:
            if type(start) is not int or type(end) is not int or start != cursor or end < start:
                return False
            cursor = end + 1
        return cursor == entry["lines"] + 1
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return False


def gate_evidence_matches(gate, row, candidate, plan_id, state):
    if not isinstance(row, dict) or row.get("status") != "pass" or row.get("candidate") != candidate:
        return False
    if not all(isinstance(row.get(k), str) and row[k].strip() for k in ("environment", "observed")):
        return False
    ref = row.get("evidence")
    key = gate["id"]
    kind = gate["kind"]
    if kind != "observation" and ref != "evidence/" + key + ".receipt.json":
        return False
    try:
        if not artifact(state, ref):
            return False
        content = (state / ref).read_bytes()
        if row.get("sha256") != digest(content):
            return False
        evidence = json.loads(content)
    except (OSError, ValueError):
        return False
    if not isinstance(evidence, dict) or (
        evidence.get("plan_id"), evidence.get("gate"), evidence.get("candidate")
    ) != (plan_id, key, candidate):
        return False
    if kind == "observation":
        source = evidence.get("source")
        return evidence.get("observed") == row["observed"] and isinstance(source, str) and bool(source.strip())
    exit_code = evidence.get("exit_code")
    if evidence.get("status") != "pass" or type(exit_code) is not int or exit_code != 0:
        return False
    if kind == "suite":
        passed, skipped = evidence.get("passed"), evidence.get("skipped")
        return (type(passed) is int and passed >= gate["min_passed"]
                and type(skipped) is int and 0 <= skipped <= gate["max_skipped"])
    return True


def assess(plan, snap, report, state):
    issues = []
    reviews = {}
    if report.get("candidate") != snap["candidate"]:
        issues.append("stale candidate")
    if report.get("findings") != []:
        issues.append("unresolved findings or missing findings list")
    coverage = report.get("coverage", {})
    if not isinstance(coverage, dict):
        issues.append("coverage must be a JSON object")
        coverage = {}
    results = report.get("results", {})
    if not isinstance(results, dict):
        issues.append("results must be a JSON object")
        results = {}
    for name, entry in snap["files"].items():
        row = coverage.get(name)
        if not isinstance(row, dict) or row.get("identity") != entry:
            issues.append("missing or stale coverage: " + name)
        elif row.get("status") == "excluded" and name in plan.get("exclusions", {}) and plan["exclusions"][name]:
            continue
        elif entry["kind"] == "deleted" and row.get("status") == "deleted":
            continue
        elif row.get("status") != "reviewed" or not read_record_matches(state, row, name, entry, reviews):
            issues.append("unreviewed file: " + name)
    for gate in plan["gates"]:
        key = gate["id"]
        row = results.get(key)
        if not gate_evidence_matches(gate, row, snap["candidate"], report["plan_id"], state):
            issues.append("unverified gate: " + key)
    return issues


def report_issues(plan, snap, plan_id, state):
    try:
        report = read(state / "report.json")
    except FileNotFoundError:
        return ["report.json is missing"]
    except OSError:
        return ["report.json could not be read"]
    except (ValueError, RecursionError):
        return ["report.json is not valid JSON"]
    if not isinstance(report, dict):
        return ["report.json must contain a JSON object"]
    if report.get("plan_id") != plan_id:
        return ["report references a different plan"]
    return assess(plan, snap, report, state)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["inventory", "seal", "approve", "authorize", "record", "verdict"])
    p.add_argument("--repo", required=True, type=Path)
    p.add_argument("--state", required=True, type=Path)
    p.add_argument("--plan-id")
    p.add_argument("--gate")
    ns = p.parse_args()
    repo = Path(os.fsdecode(git(ns.repo, "rev-parse", "--show-toplevel")).strip()).resolve()
    state = ns.state.resolve()
    if state.is_relative_to(repo):
        raise ValueError("Keep audit state outside the target checkout")
    snap = snapshot(repo)
    if ns.command == "inventory":
        write(state / "inventory.json", snap)
        print(snap["candidate"], len(snap["files"]), "paths")
        return 0
    plan = read(state / "plan.json")
    required(plan)
    if ns.command == "seal":
        record = {"repo": str(repo), "baseline": snap["candidate"], "plan": plan}
        write(state / "sealed.json", record)
        print(digest(canonical(record)))
        return 0
    record = read(state / "sealed.json")
    ident = digest(canonical(record))
    if record["repo"] != str(repo) or record["plan"] != plan:
        raise ValueError("Plan or repository changed. Seal and approve the new plan.")
    if ns.command == "approve":
        if ns.plan_id != ident or snap["candidate"] != record["baseline"]:
            raise ValueError("Plan id or baseline differs from the reviewed plan")
        write(state / "approval.json", {"id": ident})
        return 0
    if read(state / "approval.json") != {"id": ident}:
        raise ValueError("Current plan requires approval")
    if ns.command == "authorize":
        print("Approved plan", ident)
        return 0
    if ns.command == "record":
        gate = next((g for g in plan["gates"] if g["id"] == ns.gate), None)
        if not gate or gate["kind"] == "observation":
            raise ValueError("Select an approved command or suite gate")
        path = state / "evidence" / (gate["id"] + ".receipt.json")
        receipt = {"plan_id": ident, "gate": gate["id"], "candidate": snap["candidate"], "status": "running"}
        if not path.parent.resolve().is_relative_to(state):
            raise ValueError("Evidence directory escapes audit state")
        write(path, receipt)
        receipt.update(checks.execute(repo, gate))
        if snapshot(repo)["candidate"] != snap["candidate"]:
            receipt.update(status="fail", reason="checkout changed during execution")
        write(path, receipt)
        print(json.dumps(dict(receipt, evidence=path.relative_to(state).as_posix(),
                              sha256=digest(path.read_bytes()))))
        return int(receipt["status"] != "pass")
    issues = report_issues(plan, snap, ident, state)
    print(json.dumps({"ready": not issues, "candidate": snap["candidate"], "issues": issues}, indent=2))
    return int(bool(issues))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        sys.exit("Audit blocked: " + str(exc))
