"""Dispatch an approved role with a bounded text packet. The host owns edits and tools."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from resources import request
from runbook import canonical, digest, git, read, required


def approved_route(repo, state, role):
    root = Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel")).strip()).resolve()
    seal = read(state / "sealed.json")
    if seal["repo"] != str(root) or seal["plan"] != read(state / "plan.json"):
        raise ValueError("Repository or plan differs from reviewed version")
    if read(state / "approval.json") != {"id": digest(canonical(seal))}:
        raise ValueError("Plan approval missing or stale")
    required(seal["plan"])
    route = seal["plan"]["roles"][role]
    if not route.get("model") or route.get("access") != "packet-only":
        raise ValueError("Dispatch requires an exact model and packet-only access")
    return route


def dispatch(route, packet):
    provider, model = route["provider"], route["model"]
    if not model.strip() or model.startswith("-"):
        raise ValueError("Invalid model identifier")
    if provider == "ollama":
        base = route.get("endpoint", "http://127.0.0.1:11434")
        response = request(base.rstrip("/") + "/api/chat",
                           {"model": model, "messages": [{"role": "user", "content": packet}],
                            "stream": False}, timeout=600)
        return response["message"]["content"]
    if provider == "compatible":
        base = route["endpoint"]
        key = os.getenv(route["key_env"]) if route.get("key_env") else None
        headers = {"Authorization": "Bearer " + key} if key else {}
        result = request(base.rstrip("/") + "/chat/completions",
                         {"model": model, "messages": [{"role": "user", "content": packet}]},
                         headers, timeout=600)
        return result["choices"][0]["message"]["content"]
    with tempfile.TemporaryDirectory() as tmp:
        if provider == "claude":
            cmd = ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config",
                   "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "",
                   "--settings", '{"disableAllHooks":true}', "--no-session-persistence"]
        elif provider == "codex":
            cmd = ["codex", "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
                   "--sandbox", "read-only", "--skip-git-repo-check", "--model", model,
                   "--output-last-message", str(Path(tmp) / "answer"), "-"]
        else:
            raise ValueError("Use the host's permission-scoped adapter for this provider")
        proc = subprocess.run(cmd, input=packet, text=True, cwd=tmp, capture_output=True, timeout=900)
        if proc.returncode:
            raise RuntimeError(f"{provider} exited {proc.returncode}; verify access, budget and CLI compatibility")
        return (Path(tmp) / "answer").read_text() if provider == "codex" else proc.stdout


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--state", type=Path, required=True)
    p.add_argument("--role", required=True)
    args = p.parse_args()
    try:
        route = approved_route(args.repo, args.state, args.role)
        packet = sys.stdin.read(200_001)
        if not packet.strip() or len(packet) > 200_000:
            raise ValueError("Provide a non-empty, scoped text packet up to 200000 characters")
        answer = dispatch(route, packet)
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Empty provider response")
        print(answer)
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit("Dispatch blocked: " + type(exc).__name__ + " " + str(exc)[:200])
