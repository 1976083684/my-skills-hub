#!/usr/bin/env python3
"""Safely provision project-local Playwright MCP configuration (Python 3.9+; Codex TOML needs 3.11+)."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

try:
    import tomllib
except ImportError:  # Python 3.9/3.10: TOML is only needed by the Codex compatibility profile.
    tomllib = None

SERVER_NAME = "playwright"
RUNTIME_RELATIVE = Path(".harness/browser-mcp")
ENTRY_RELATIVE = Path("node_modules/@playwright/mcp/cli.js")
BROWSER_ASSETS = ("package.json", "package-lock.json")

# --- AI 工具兼容登记表 -------------------------------------------------
# 新增 AI 工具：在 CLIENT_PROFILES 增加一项，并在 detect 中选用已有探测器。
#   label        报告与错误信息中的可读名称
#   config_path  项目级配置文件（相对项目根）
#   format       配置格式：json / toml（toml 需要 Python 3.11+ 的 tomllib）
#   server_key   配置中保存 MCP 服务的字段名
#   detect       统一仅探测 project；兼容布局不读取用户级声明
CLIENT_PROFILES = {
    "project": {
        "label": "当前项目通用（.mcp.json）",
        "config_path": ".mcp.json",
        "format": "json",
        "server_key": "mcpServers",
        "detect": "project",
    },
    "claude": {
        "label": "Claude Code（.mcp.json）",
        "config_path": ".mcp.json",
        "format": "json",
        "server_key": "mcpServers",
        "detect": "project",
    },
    "codex": {
        "label": "OpenAI Codex CLI（.codex/config.toml）",
        "config_path": ".codex/config.toml",
        "format": "toml",
        "server_key": "mcp_servers",
        "detect": "project",
    },
}

CLIENT_ALIASES = {"both": ("codex", "claude")}


def client_names(client):
    """Expand a client selector such as `both` into concrete profiles."""
    return list(CLIENT_ALIASES.get(client, (client,)))


def parse_client_config(data, profile, source):
    """Parse an existing client configuration according to its registered format."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError as error:
        raise ValueError(f"Invalid {source}: {error}") from error
    if profile["format"] == "json":
        return json.loads(text)
    if profile["format"] == "toml":
        if tomllib is None:
            raise ValueError(f"{profile['label']} 的 TOML 配置需要 Python 3.11+ 的 tomllib；请改用 --client project 或升级 Python")
        return tomllib.loads(text)
    raise ValueError(f"Unsupported client config format: {profile['format']}")


def within(project, path):
    if not path.resolve().is_relative_to(project.resolve()):
        raise ValueError(f"Destination escapes project: {path}")
    return path


def run(command, cwd=None, timeout=60):
    try:
        result = subprocess.run(command, cwd=str(cwd) if cwd else None,
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout)
        return result.returncode, ((result.stdout or "") + (result.stderr or "")).strip()
    except FileNotFoundError:
        return 127, f"Command not found: {command[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"Timeout after {timeout}s: {command[0]}"
    except OSError as error:
        return 126, str(error)


def tool(name):
    return shutil.which(name)


def invoke(found, arguments):
    if os.name == "nt" and found.lower().endswith((".cmd", ".bat")):
        return ["cmd", "/c", found, *arguments]
    return [found, *arguments]


def atomic_write(project, path, data):
    within(project, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".harness-" + uuid.uuid4().hex + ".tmp")
    try:
        within(project, temporary).write_bytes(data)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def mentions_playwright(name, specification):
    if "playwright" in name.lower():
        return True
    if not isinstance(specification, dict):
        return False
    command = str(specification.get("command", "")).replace("\\", "/").lower()
    arguments = specification.get("args", [])
    if not isinstance(arguments, list):
        arguments = []
    values = [command] + [str(value).replace("\\", "/").lower() for value in arguments]
    return any("@playwright/mcp" in value or "playwright/mcp/" in value for value in values)


def config_plan(project, client):
    """读取并校验指定 AI 工具的 MCP 配置，判断是否已有 Playwright 声明。"""
    profile = CLIENT_PROFILES[client]
    relative = Path(profile["config_path"])
    path = within(project, project / relative)
    if path.exists() and not path.is_file():
        raise ValueError(f"Configuration is not a file: {relative.as_posix()}")
    original = path.read_bytes() if path.is_file() else None
    document = {}
    if original is not None:
        try:
            document = parse_client_config(original, profile, relative.as_posix())
        except ValueError as error:
            raise ValueError(f"Invalid {relative.as_posix()}: {error}") from error
        if not isinstance(document, dict):
            raise ValueError(f"Configuration root must be an object: {relative.as_posix()}")
    key = profile["server_key"]
    servers = document.get(key, {})
    if not isinstance(servers, dict):
        raise ValueError(f"{relative.as_posix()} has a non-object {key}")
    if any(not isinstance(specification, dict) for specification in servers.values()):
        raise ValueError(f"{relative.as_posix()} contains a non-object MCP server declaration")
    existing = any(mentions_playwright(name, spec) for name, spec in servers.items())
    return {"client": client, "profile": profile, "path": path, "original": original,
            "document": document, "existing": existing,
            "scope": "project" if existing else "missing"}


def detect_client_config(project, client):
    """Project declarations are authoritative for every compatibility profile."""
    return False, "Only project configuration is consulted; no global configuration or client CLI is read"


def current_bytes(path):
    return path.read_bytes() if path.is_file() else None


def register(project, plan, entry):
    """只追加 Playwright 声明，保留其他服务：TOML 按文本追加，JSON 解析后合并。"""
    path = within(project, plan["path"])
    if current_bytes(path) != plan["original"]:
        raise ValueError(f"Configuration changed during installation; not overwritten: {path.relative_to(project)}")
    profile = plan["profile"]
    if profile["format"] == "toml":
        if tomllib is None:
            raise ValueError(f"{profile['label']} 的 TOML 配置需要 Python 3.11+ 的 tomllib；请改用 --client project 或升级 Python")
        original = plan["original"] or b""
        newline = "\r\n" if b"\r\n" in original else "\n"
        separator = b"" if not original else (newline if original.endswith(b"\n") else newline * 2).encode("utf-8")
        block = newline.join([f"[{profile['server_key']}.{SERVER_NAME}]", 'command = "node"',
                              "args = [" + json.dumps(str(entry), ensure_ascii=False) + "]", ""])
        data = original + separator + block.encode("utf-8")
        tomllib.loads(data.decode("utf-8-sig"))
    elif profile["format"] == "json":
        document = plan["document"]
        document.setdefault(profile["server_key"], {})[SERVER_NAME] = {"command": "node", "args": [str(entry)]}
        data = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    else:
        raise ValueError(f"Unsupported client config format: {profile['format']}")
    atomic_write(project, path, data)


def runtime_plan(project, bundle):
    runtime = within(project, project / RUNTIME_RELATIVE)
    entry = within(project, runtime / ENTRY_RELATIVE)
    if runtime.exists() and not runtime.is_dir():
        raise ValueError("Runtime destination is not a directory")
    for relative in [Path("node_modules"), *map(Path, BROWSER_ASSETS)]:
        within(project, runtime / relative)
    assets = []
    for name in BROWSER_ASSETS:
        source = bundle / "assets/browser-mcp" / name
        if not source.is_file() or not source.resolve().is_relative_to(bundle.resolve()):
            raise ValueError(f"Missing or unsafe bundled browser asset: {name}")
        data = source.read_bytes()
        path = within(project, runtime / name)
        if path.exists() and (not path.is_file() or path.read_bytes() != data):
            raise ValueError(f"Existing runtime asset differs; preserved without overwrite: {path.relative_to(project)}")
        assets.append((path, data))
    modules = runtime / "node_modules"
    if not entry.is_file() and modules.is_dir() and any(modules.iterdir()):
        raise ValueError("Existing node_modules lacks the expected entry; preserved without npm ci overwrite")
    return runtime, entry, assets


def install(args, bundle=None):
    project = Path(args.project_root).expanduser().resolve()
    bundle = Path(bundle).resolve() if bundle else Path(__file__).resolve().parent.parent
    client = args.client
    mode = getattr(args, "mode", "full")
    dry_run = bool(getattr(args, "dry_run", False))
    detect_only = bool(getattr(args, "detect_only", False))
    result = {"project": str(project), "client": client, "mode": mode,
              "server": SERVER_NAME, "dryRun": dry_run, "detectOnly": detect_only,
              "checks": [], "configs": [], "changed": [], "runtimeVerified": False,
              "sessionReady": False, "reloadRequired": True, "status": None}
    try:
        if project.exists() and not project.is_dir():
            raise ValueError("Project root must be a directory")
        if (client != "both" and client not in CLIENT_PROFILES) or mode not in ("full", "skills"):
            raise ValueError("Invalid client or initialization mode")
        clients = client_names(client)
        # 先确认 TOML 解析能力可用，避免安装到一半才失败。
        for name in clients:
            profile = CLIENT_PROFILES[name]
            if profile["format"] == "toml" and tomllib is None:
                raise ValueError(f"{profile['label']} 需要 Python 3.11+ 的 tomllib；请改用 --client project 或升级 Python")
        # Parse every requested project configuration before npm or any file mutation.
        plans = [config_plan(project, name) for name in clients]
        entry = within(project, project / RUNTIME_RELATIVE / ENTRY_RELATIVE)
        ignore = within(project, project / ".gitignore") if mode == "full" else None
        if ignore and ignore.exists() and not ignore.is_file():
            raise ValueError(".gitignore is not a file")
        for plan in plans:
            if not plan["existing"]:
                found, message = detect_client_config(project, plan["client"])
                result["checks"].append({"name": plan["client"] + " client declaration", "passed": found, "message": message})
                if found:
                    plan["existing"], plan["scope"] = True, "client"
            result["configs"].append({"client": plan["client"], "path": plan["path"].relative_to(project).as_posix(),
                                      "scope": plan["scope"], "added": False, "verification": "declaration_only"})
        pending = [plan for plan in plans if not plan["existing"]]
        node, npm = tool("node"), tool("npm")
        if entry.is_file() and node:
            code, _ = run(invoke(node, [str(entry), "--help"]), cwd=project, timeout=60)
            result["runtimeVerified"] = code == 0
            result["checks"].append({"name": "local runtime --help", "passed": code == 0, "exitCode": code})
        if not pending:
            result["status"] = "runtime_ready" if result["runtimeVerified"] else "configured"
            result["message"] = "Existing declarations preserved. Configuration or --help does not prove the current client session has loaded MCP tools."
            return result, 0
        runtime, entry, assets = runtime_plan(project, bundle)
        result["plannedConfigs"] = [plan["path"].relative_to(project).as_posix() for plan in pending]
        if detect_only:
            result["status"] = "missing"
            result["message"] = "Requested clients lack a Playwright declaration; detect-only made no changes."
            return result, 0
        if not node or (not entry.is_file() and not npm):
            result["status"] = "blocked"
            result["message"] = "Node is required; npm is also required when the bundled runtime is missing. No files changed."
            result["prerequisites"] = {"node": bool(node), "npm": bool(npm)}
            return result, 3
        if entry.is_file() and not result["runtimeVerified"]:
            result["status"] = "failed"
            result["message"] = "Existing runtime failed --help; kept intact instead of repairing or overwriting it."
            return result, 2
        if dry_run:
            result["status"] = "planned"
            result["message"] = "Would install pinned browser assets if missing and add only absent client declarations; no files changed."
            return result, 0
        if not entry.is_file():
            for path, data in assets:
                if not path.exists():
                    atomic_write(project, path, data)
                    result["changed"].append(path.relative_to(project).as_posix())
            code, _ = run(invoke(npm, ["ci", "--no-audit", "--no-fund", "--loglevel=error"]), cwd=runtime,
                          timeout=getattr(args, "timeout", 900))
            result["checks"].append({"name": "npm ci", "passed": code == 0, "exitCode": code})
            if code != 0:
                result["status"] = "failed"
                result["message"] = "npm ci failed; client configurations were not changed. Existing project content was preserved."
                return result, 2
            within(project, entry)
            if not entry.is_file():
                raise ValueError("npm completed but the expected Playwright entry is missing")
            code, _ = run(invoke(node, [str(entry), "--help"]), cwd=project, timeout=60)
            result["checks"].append({"name": "local runtime --help", "passed": code == 0, "exitCode": code})
            if code != 0:
                result["status"] = "failed"
                result["message"] = "Installed runtime failed --help; client configurations were not changed."
                return result, 2
            result["runtimeVerified"] = True
        for plan in pending:
            register(project, plan, entry.resolve())
            relative = plan["path"].relative_to(project).as_posix()
            result["changed"].append(relative)
            for config in result["configs"]:
                if config["client"] == plan["client"]:
                    config.update(scope="project", added=True)
        if mode == "full" and getattr(args, "manage_ignore", True):
            original = ignore.read_bytes() if ignore.is_file() else b""
            if not any(line.strip() == b"/.harness/" for line in original.splitlines()):
                newline = b"\r\n" if b"\r\n" in original else b"\n"
                suffix = b"" if not original or original.endswith(b"\n") else newline
                atomic_write(project, ignore, original + suffix + b"/.harness/" + newline)
                result["changed"].append(".gitignore")
        result["status"] = "runtime_ready"
        result["message"] = "Local runtime passed --help and missing project declarations were added. Trust/reload the project in the client before checking actual MCP tools."
        return result, 0
    except (OSError, ValueError, TypeError) as error:
        result["status"] = "failed"
        result["message"] = str(error)
        return result, 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--client", choices=[*CLIENT_PROFILES, *CLIENT_ALIASES], default="project")
    parser.add_argument("--mode", choices=["full", "skills"], default="full")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--detect-only", action="store_true")
    parser.add_argument("--timeout", type=int, default=900)
    result, code = install(parser.parse_args())
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
