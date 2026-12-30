"""Inventory local agent resources without printing credentials or invoking inference."""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CODEX_CATALOG_TIMEOUT_SECONDS = 12


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, body=None, headers=None, timeout=3):
    parsed = urllib.parse.urlsplit(url)
    if parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Use a base URL without embedded credentials")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and
                                         parsed.hostname in ("localhost", "127.0.0.1", "::1")):
        raise ValueError("Remote providers require HTTPS")
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as res:
        raw = res.read(8_000_001)
        if len(raw) > 8_000_000:
            raise ValueError("Provider response too large")
        return json.loads(raw)


def codex_catalog():
    """Use the authenticated CLI's app-server protocol without launching a model turn."""
    import queue
    import threading
    from time import monotonic
    with tempfile.TemporaryDirectory() as tmp, subprocess.Popen(
        ["codex", "app-server"], cwd=tmp, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, encoding="utf-8"
    ) as proc:
        lines = queue.Queue()
        def drain():
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)
        threading.Thread(target=drain, daemon=True).start()
        def send(msg):
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
        deadline = monotonic() + CODEX_CATALOG_TIMEOUT_SECONDS
        def call(i, method, params):
            send({"id": i, "method": method, "params": params})
            while True:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError("Model catalog lookup timed out")
                try:
                    line = lines.get(timeout=remaining)
                except queue.Empty:
                    raise TimeoutError("Model catalog lookup timed out") from None
                if line is None:
                    raise ValueError("provider stopped")
                obj = json.loads(line)
                if obj.get("id") == i:
                    return obj["result"]
        try:
            call(1, "initialize", {"clientInfo": {"name": "readiness", "version": "1"}})
            send({"method": "initialized", "params": {}})
            models, cursor, i = [], None, 2
            seen_cursors = set()
            while True:
                result = call(i, "model/list", {"cursor": cursor, "limit": 100})
                models.extend(row.get("model") or row["id"] for row in result["data"])
                cursor = result.get("nextCursor")
                if not cursor:
                    return models
                if cursor in seen_cursors:
                    raise ValueError("Repeated model catalog cursor")
                seen_cursors.add(cursor)
                i += 1
        finally:
            proc.kill()


def discover(repo, endpoints, cloud, offline=False):
    home = Path.home()
    codex = Path(os.getenv("CODEX_HOME", home / ".codex"))
    agents = ["claude", "codex", "ollama", "gemini", "opencode", "copilot", "aider", "goose",
              "agent", "llama-server", "lmstudio", "lms", "vllm"]
    data = {"executables": [a for a in agents if shutil.which(a)], "catalogs": {}, "mcp": {},
            "skills": {}, "errors": []}
    configs = [(repo / ".mcp.json", "json"), (home / ".claude.json", "json"),
               (repo / ".gemini/settings.json", "json"), (home / ".gemini/settings.json", "json"),
               (codex / "config.toml", "toml"), (repo / ".codex/config.toml", "toml")]
    for path, fmt in configs:
        if not path.is_file():
            continue
        try:
            raw = path.read_text()
            obj = tomllib.loads(raw) if fmt == "toml" else json.loads(raw)
            servers = set(obj.get("mcpServers", {})) | set(obj.get("mcp_servers", {}))
            servers.update(obj.get("projects", {}).get(str(repo), {}).get("mcpServers", {}))
            data["mcp"][str(path)] = sorted(servers)
        except (OSError, ValueError, TypeError, AttributeError):
            data["errors"].append("Unreadable configuration: " + str(path))
    for root in [home / ".agents/skills", codex / "skills", home / ".claude/skills",
                 repo / ".agents/skills", repo / ".claude/skills", repo / "skills"]:
        if root.is_dir():
            data["skills"][str(root)] = sorted(p.parent.name for p in root.glob("*/SKILL.md"))
    def catalog(label, fn):
        try:
            data["catalogs"][label] = {"status": "listed", "models": fn()}
        except Exception as exc:
            data["catalogs"][label] = {"status": "unverified", "reason": type(exc).__name__}
    if not offline and "codex" in data["executables"]:
        catalog("codex", codex_catalog)
    if not offline:
        catalog("ollama", lambda: [m["name"] for m in request(
        os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/") + "/api/tags")["models"]])
    for base in ([] if offline else endpoints):
        catalog(base, lambda: [m["id"] for m in request(base.rstrip("/") + "/models")["data"]])
    if not offline and cloud and os.getenv("ANTHROPIC_API_KEY"):
        def anthropic():
            headers = {"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"}
            models, cursor = [], ""
            while True:
                params = {"limit": "1000"}
                if cursor:
                    params["after_id"] = cursor
                url = "https://api.anthropic.com/v1/models?" + urllib.parse.urlencode(params)
                response = request(url, headers=headers)
                models.extend(m["id"] for m in response["data"])
                if not response.get("has_more"):
                    return models
                next_cursor = response["last_id"]
                if not next_cursor or next_cursor == cursor:
                    raise ValueError("Invalid pagination cursor")
                cursor = next_cursor
        catalog("anthropic-api", anthropic)
    if not offline and cloud and os.getenv("OPENAI_API_KEY"):
        catalog("openai-api", lambda: [m["id"] for m in request("https://api.openai.com/v1/models",
            headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]})["data"]])
    paths = subprocess.run(["git", "-C", str(repo), "ls-files", "-z", "--cached", "--others",
                            "--exclude-standard"], capture_output=True, check=True).stdout
    names = [name.casefold() for name in os.fsdecode(paths).split("\0") if name]
    suffixes = {"dotnet": (".csproj", ".fsproj", ".sln", ".slnx"),
                "web": (".html", ".tsx", ".jsx", ".astro", ".vue", ".svelte", ".razor", "playwright.config.ts"),
                "azure": ("host.json", ".bicep", "azure.yaml"),
                "infra": ("dockerfile", ".tf", ".bicep", "compose.yaml"),
                "service": ("host.json", "openapi.yaml", "openapi.json", "asgi.py", "wsgi.py")}
    manifests = {
        "python": {"pyproject.toml", "requirements.txt", "pipfile", "setup.py"},
        "javascript": {"package.json", "deno.json", "deno.jsonc"},
        "go": {"go.mod", "go.work"}, "rust": {"cargo.toml"},
        "jvm": {"pom.xml", "build.gradle", "build.gradle.kts"},
        "mobile": {"androidmanifest.xml", "pubspec.yaml", "project.pbxproj"},
        "data": {"alembic.ini", "schema.prisma", "flyway.conf"},
    }
    hints = {k for k, endings in suffixes.items() if any(n.endswith(endings) for n in names)}
    basenames = {n.rsplit("/", 1)[-1] for n in names}
    hints.update(k for k, markers in manifests.items() if markers & basenames)
    if any("/migrations/" in "/" + n for n in names):
        hints.add("data")
    if any(".github/workflows/" in n for n in names):
        hints.add("ci")
    registry = json.loads((Path(__file__).resolve().parent.parent / "references/integrations.json").read_text())
    data["project_hints"] = sorted(hints)
    data["candidates_to_resolve"] = {k: registry[k] for k in ["core", *sorted(hints)]}
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--endpoint", action="append", default=[], help="Explicit OpenAI-compatible base URL")
    parser.add_argument("--cloud-catalogs", action="store_true")
    parser.add_argument("--offline", action="store_true", help="Only inspect files and executable names; skip all provider calls")
    args = parser.parse_args()
    print(json.dumps(discover(args.repo.resolve(), args.endpoint, args.cloud_catalogs, args.offline), indent=2))
