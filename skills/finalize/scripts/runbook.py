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


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True).encode()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL)


def snapshot(repo):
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
                for chunk in iter(lambda: stream.read(1048576), b""):
                    h.update(chunk)
            files[name] = {"kind": "binary" if b"\0" in first else "text",
                           "sha": h.hexdigest(), "mode": mode & 0o777}
        elif path.is_dir() and (path / ".git").exists():
            nested = Path(os.fsdecode(git(path, "rev-parse", "--show-toplevel")).strip()).resolve()
            if nested != path.resolve():
                raise ValueError("Nested repository root mismatch: " + name)
            files[name] = {"kind": "submodule", "candidate": snapshot(path)["candidate"]}
        else:
            files[name] = {"kind": "directory-or-special"}
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "HEAD"],
                          capture_output=True).stdout.decode().strip() or "unborn"
    return {"head": head, "files": files, "candidate": digest(canonical([head, files]))}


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
    return ids


def artifact(state, ref):
    if not isinstance(ref, str) or not ref:
        return False
    base = (state / "evidence").resolve()
    path = (state / ref).resolve()
    return path.is_relative_to(base) and path.is_file() and path.stat().st_size > 0


def assess(plan, snap, report, state):
    issues = []
    if report.get("candidate") != snap["candidate"]:
        issues.append("stale candidate")
    if report.get("findings") != []:
        issues.append("unresolved findings or missing findings list")
    for name, entry in snap["files"].items():
        row = report.get("coverage", {}).get(name, {})
        if row.get("identity") != entry:
            issues.append("missing or stale coverage: " + name)
        elif row.get("status") == "excluded" and name in plan.get("exclusions", {}) and plan["exclusions"][name]:
            continue
        elif entry["kind"] == "deleted" and row.get("status") == "deleted":
            continue
        elif row.get("status") != "reviewed" or not artifact(state, row.get("evidence")):
            issues.append("unreviewed file: " + name)
    for gate in required(plan):
        row = report.get("results", {}).get(gate, {})
        if (row.get("status") != "pass" or row.get("candidate") != snap["candidate"]
                or not artifact(state, row.get("evidence"))
                or not all(row.get(k) for k in ("environment", "observed"))):
            issues.append("unverified gate: " + gate)
    return issues


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["inventory", "seal", "approve", "authorize", "verdict"])
    p.add_argument("--repo", required=True, type=Path)
    p.add_argument("--state", required=True, type=Path)
    p.add_argument("--plan-id")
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
    report = read(state / "report.json")
    if report.get("plan_id") != ident:
        raise ValueError("Report references a different plan")
    issues = assess(plan, snap, report, state)
    print(json.dumps({"ready": not issues, "candidate": snap["candidate"], "issues": issues}, indent=2))
    return int(bool(issues))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        sys.exit("Audit blocked: " + str(exc))
