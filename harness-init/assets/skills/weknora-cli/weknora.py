#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""weknora-cli — 可移植的 WeKnora 知识库命令行客户端。

仅依赖 Python 3.8+ 标准库。完整覆盖 WeKnora MCP Server 的 31 个工具，
并额外提供本地 .kb 目录同步能力（init/status/push/pull）。

用法示例：
    python weknora.py kb list
    python weknora.py search "CMS 架构" --kb "CMS项目开发知识库-mjh"
    python weknora.py chat ask "项目用了什么缓存方案？" --kb "CMS项目开发知识库-mjh"

配置（优先级从高到低）：
    --config 文件 > 环境变量 > <技能目录>/.weknora.env
    > ./.weknora.env > ./.kb/kb.env > ~/.weknora/env

技能目录下的 .weknora.env 与 SKILL.md 同级，随技能一起分发；
切换测试环境或服务地址变更时，改这一个文件即可。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

VERSION = "1.0.0"
DEFAULT_BASE_URL = "https://brainhub.hmglog.com/api/v1"
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
DEFAULT_TIMEOUT = 60
DEFAULT_CHAT_TIMEOUT = 120

CONFIG_KEYS = ("WEKNORA_BASE_URL", "WEKNORA_API_KEY", "WEKNORA_TIMEOUT",
               "WEKNORA_CHAT_TIMEOUT",
               "WEKNORA_VERIFY_SSL", "WEKNORA_KB_ID")

# 与 SKILL.md 同级：配置文件随技能目录一起分发，环境切换只改这一处
SKILL_DIR = Path(__file__).resolve().parent
SKILL_ENV_FILE = SKILL_DIR / ".weknora.env"

ENV_TEMPLATE = """# WeKnora 连接配置（与 SKILL.md 同级，切勿提交到 git）
# 切换测试环境或服务地址变更时，修改此文件即可。
WEKNORA_BASE_URL=https://brainhub.hmglog.com/api/v1
WEKNORA_API_KEY=

# 可选：请求超时（秒）
# WEKNORA_TIMEOUT=60

# 可选：false 时跳过 SSL 证书校验（仅自签名开发环境）
# WEKNORA_VERIFY_SSL=true

# 可选：默认知识库（名称或 UUID），不填则命令中必须传 --kb
# WEKNORA_KB_ID=

# 可选：RAG 问答读取超时（秒），服务端生成慢时调大
# WEKNORA_CHAT_TIMEOUT=120
"""


# --------------------------------------------------------------------------
# 错误与输出
# --------------------------------------------------------------------------

class CliError(Exception):
    def __init__(self, message: str, code: int = 1, detail: object = None):
        super().__init__(message)
        self.code = code
        self.detail = detail


def die(message: str, code: int = 1) -> "NoReturn":
    raise CliError(message, code)


def mask_secret(value: str) -> str:
    if not value:
        return "(未设置)"
    return value[:6] + "..." + value[-4:] if len(value) > 12 else "***"


def emit(obj, args) -> None:
    """默认输出格式化 JSON；--raw 输出紧凑 JSON。"""
    if getattr(args, "raw", False):
        print(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))


def emit_data(resp, args) -> None:
    """输出接口返回的 data 字段（缺失时输出整个响应）。"""
    if isinstance(resp, dict) and "data" in resp:
        emit(resp["data"], args)
    else:
        emit(resp, args)


# --------------------------------------------------------------------------
# 配置
# --------------------------------------------------------------------------

def read_env_file(path: Path) -> dict:
    values: dict = {}
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key, val = key.strip(), val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                if key:
                    values[key] = val
    except OSError:
        pass
    return values


def env_file_paths() -> list:
    """默认配置文件，按优先级从高到低。"""
    return [SKILL_ENV_FILE,
            Path.cwd() / ".weknora.env",
            Path.cwd() / ".kb" / "kb.env",
            Path.home() / ".weknora" / "env"]


def resolve_env_path(args=None) -> Path:
    """当前生效的配置文件：--config > 第一个存在的默认文件 > 技能目录模板位置。"""
    if args is not None and getattr(args, "config", None):
        return Path(args.config).expanduser()
    for path in env_file_paths():
        if path.is_file():
            return path
    return SKILL_ENV_FILE


def missing_key_message() -> str:
    return (
        "缺少 WEKNORA_API_KEY。\n"
        f"请编辑技能配置文件（与 SKILL.md 同级）：\n  {SKILL_ENV_FILE}\n"
        "文件不存在时先执行: weknora.py config init\n"
        "切换测试环境或服务地址变更时，同样修改该文件中的 WEKNORA_BASE_URL。\n"
        "配置优先级: --config > 环境变量 > 技能目录 .weknora.env "
        "> ./.weknora.env > ./.kb/kb.env > ~/.weknora/env"
    )


def load_settings(args, require_key: bool = True) -> dict:
    values: dict = {}
    origins: dict = {}
    # 1) 默认配置文件：低优先级先读，高优先级覆盖（空值不覆盖）
    for path in reversed(env_file_paths()):
        for key, val in read_env_file(path).items():
            if val != "":
                values[key] = val
                origins[key] = str(path)
    # 2) 环境变量
    for key in CONFIG_KEYS:
        if os.environ.get(key):
            values[key] = os.environ[key]
            origins[key] = "(环境变量)"
    # 3) 显式 --config（最高优先级）
    if getattr(args, "config", None):
        cfg_path = Path(args.config).expanduser()
        if not cfg_path.is_file():
            die(f"配置文件不存在: {cfg_path}")
        for key, val in read_env_file(cfg_path).items():
            values[key] = val
            origins[key] = str(cfg_path)
    # 4) 命令行直接覆盖
    if getattr(args, "base_url", None):
        values["WEKNORA_BASE_URL"] = args.base_url
        origins["WEKNORA_BASE_URL"] = "(命令行 --base-url)"
    if getattr(args, "api_key", None):
        values["WEKNORA_API_KEY"] = args.api_key
        origins["WEKNORA_API_KEY"] = "(命令行 --api-key)"
    if getattr(args, "timeout", None):
        values["WEKNORA_TIMEOUT"] = str(args.timeout)
    if getattr(args, "insecure", False):
        values["WEKNORA_VERIFY_SSL"] = "false"

    base_url = values.get("WEKNORA_BASE_URL", DEFAULT_BASE_URL).strip()
    api_key = values.get("WEKNORA_API_KEY", "").strip()
    if require_key and not api_key:
        die(missing_key_message())
    try:
        timeout = int(values.get("WEKNORA_TIMEOUT", DEFAULT_TIMEOUT))
    except ValueError:
        timeout = DEFAULT_TIMEOUT
    try:
        chat_timeout = int(values.get("WEKNORA_CHAT_TIMEOUT", DEFAULT_CHAT_TIMEOUT))
    except ValueError:
        chat_timeout = DEFAULT_CHAT_TIMEOUT
    verify_ssl = str(values.get("WEKNORA_VERIFY_SSL", "true")).lower() != "false"
    return {
        "base_url": base_url.rstrip("/"),
        "api_key": api_key,
        "timeout": timeout,
        "chat_timeout": chat_timeout,
        "verify_ssl": verify_ssl,
        "default_kb": values.get("WEKNORA_KB_ID", "").strip(),
        "config_path": resolve_env_path(args),
        "origins": origins,
        "values": values,
    }


# --------------------------------------------------------------------------
# HTTP 客户端
# --------------------------------------------------------------------------

class Client:
    def __init__(self, base_url: str, api_key: str, timeout: int = DEFAULT_TIMEOUT,
                 chat_timeout: int = DEFAULT_CHAT_TIMEOUT,
                 verify_ssl: bool = True, verbose: bool = False):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.chat_timeout = chat_timeout
        self.verify_ssl = verify_ssl
        self.verbose = verbose

    # -- 底层请求 --------------------------------------------------------
    def _opener(self):
        context = ssl.create_default_context()
        if not self.verify_ssl:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context))

    def request(self, method: str, path: str, body=None, params=None,
                files=None, timeout: int = None, stream: bool = False):
        url = self.base_url + path
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            if clean:
                url += "?" + urllib.parse.urlencode(clean)
        headers = {
            "X-API-Key": self.api_key,
            "Accept": "application/json",
            "User-Agent": f"weknora-cli/{VERSION}",
        }
        data = None
        if files is not None:
            enc_body, content_type = _encode_multipart(files["fields"], files["files"])
            data = enc_body
            headers["Content-Type"] = content_type
        elif body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        if self.verbose:
            print(f"[weknora-cli] {method} {url}", file=sys.stderr)

        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            resp = self._opener().open(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise CliError(
                _format_http_error(exc.code, method, path, detail),
                code=1,
                detail=detail,
            )
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            raise CliError(f"无法连接 {self.base_url}: {reason}")
        except TimeoutError:
            raise CliError(f"请求超时（{timeout or self.timeout}s）: {method} {path}")

        if stream:
            return resp
        with resp:
            raw = resp.read()
        if not raw:
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            return {"raw": raw.decode("utf-8", errors="replace")}
        if isinstance(parsed, dict) and parsed.get("success") is False:
            raise CliError(_format_api_error(parsed), detail=parsed)
        return parsed

    # -- 便捷方法 --------------------------------------------------------
    def get(self, path, params=None):
        return self.request("GET", path, params=params)

    def post(self, path, body=None):
        return self.request("POST", path, body=body)

    def put(self, path, body=None):
        return self.request("PUT", path, body=body)

    def delete(self, path):
        return self.request("DELETE", path)

    # -- SSE ------------------------------------------------------------
    def consume_sse(self, path: str, body: dict, timeout: int = None) -> dict:
        resp = self.request("POST", path, body=body,
                            timeout=timeout or self.chat_timeout,
                            stream=True)
        answer_chunks: list = []
        references: list = []
        data_lines: list = []
        first_line = True
        with resp:
            for raw in resp:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if first_line:
                    line = line.removeprefix("﻿")
                    first_line = False
                if line:
                    field, _, value = line.partition(":")
                    if field == "data":
                        if value.startswith(" "):
                            value = value[1:]
                        data_lines.append(value)
                    continue
                if not data_lines:
                    continue
                payload = "\n".join(data_lines)
                data_lines = []
                try:
                    event = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                rtype = event.get("response_type", "")
                if rtype == "answer":
                    chunk = event.get("content", "")
                    if chunk:
                        answer_chunks.append(chunk)
                elif rtype == "references":
                    references = event.get("knowledge_references") or []
                elif rtype == "error":
                    raise CliError(f"服务端返回错误: {event.get('content', 'unknown')}")
                elif rtype == "complete":
                    break
        return {"answer": "".join(answer_chunks), "references": references}


def _format_http_error(code: int, method: str, path: str, detail: str) -> str:
    try:
        parsed = json.loads(detail)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, dict):
        err = parsed.get("error")
        if isinstance(err, dict):
            msg = err.get("message") or err.get("code")
        elif isinstance(err, str):
            msg = err
        else:
            msg = parsed.get("message") or parsed.get("detail")
        if msg:
            return f"HTTP {code}: {msg}"
    snippet = detail.strip().replace("\n", " ")[:300]
    return f"HTTP {code} ({method} {path}): {snippet}"


def _format_api_error(resp: dict) -> str:
    err = resp.get("error")
    if isinstance(err, dict):
        msg = err.get("message") or err.get("code")
    elif isinstance(err, str):
        msg = err
    else:
        msg = resp.get("message")
    if msg:
        return f"接口返回失败: {msg}"
    return "接口返回失败: " + json.dumps(resp, ensure_ascii=False)[:300]


def _encode_multipart(fields: dict, files: dict):
    boundary = "----WeKnoraCli" + uuid.uuid4().hex
    parts: list = []
    for key, val in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{val}\r\n'.encode("utf-8")
        )
    for key, item in files.items():
        filename, content, ctype = item
        parts.append(
            (f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; '
             f'filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n').encode("utf-8")
        )
        parts.append(content)
        parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


# --------------------------------------------------------------------------
# 通用工具
# --------------------------------------------------------------------------

def normalize_kb_entries(resp) -> list:
    data = resp.get("data", resp) if isinstance(resp, dict) else resp
    if isinstance(data, dict):
        data = data.get("list", data.get("items", []))
    out = []
    for item in (data or []):
        if not isinstance(item, dict):
            continue
        nested = item.get("knowledge_base")
        if isinstance(nested, dict) and nested.get("id"):
            out.append(nested)
        elif item.get("id"):
            out.append(item)
    return out


def resolve_kb_id(client: Client, kb: str) -> str:
    if not kb:
        die("缺少知识库参数 --kb（名称或 UUID）。可在配置文件设置 WEKNORA_KB_ID 作为默认知识库")
    if UUID_RE.match(kb):
        return kb
    candidates = []
    for path in ("/knowledge-bases", "/shared-knowledge-bases"):
        try:
            for entry in normalize_kb_entries(client.get(path)):
                candidates.append(entry)
                if str(entry.get("name", "")).lower() == kb.lower():
                    return entry["id"]
        except CliError:
            continue
    names = ", ".join(f"{c.get('name')} ({c.get('id')})" for c in candidates[:10]) or "（无可见知识库）"
    die(f"未找到知识库 {kb!r}。可用知识库: {names}")


def resolve_agent_id(client: Client, agent: str) -> str:
    if UUID_RE.match(agent):
        return agent
    resp = client.get("/agents", params={"page": 1, "page_size": 200})
    data = resp.get("data", resp) if isinstance(resp, dict) else resp
    if isinstance(data, dict):
        data = data.get("list", data.get("items", []))
    for item in (data or []):
        if not isinstance(item, dict):
            continue
        if item.get("id") == agent:
            return item["id"]
        if str(item.get("name", "")).lower() == agent.lower():
            return item["id"]
    names = ", ".join(f"{i.get('name')} ({i.get('id')})" for i in (data or [])[:10] if isinstance(i, dict))
    die(f"未找到 Agent {agent!r}。可用 Agent: {names or '（无）'}")


def read_text_arg(args) -> str:
    if getattr(args, "file", None):
        path = Path(args.file)
        if not path.is_file():
            die(f"文件不存在: {path}")
        return path.read_text(encoding="utf-8")
    if getattr(args, "content", None) is not None:
        return args.content
    if not sys.stdin.isatty():
        return sys.stdin.read()
    die("需要内容：使用 --file、--content，或通过标准输入传入")


def require_yes(args, target: str) -> None:
    if not getattr(args, "yes", False):
        die(f"拒绝执行删除 {target}：请确认后加 --yes", code=2)


def is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


# --------------------------------------------------------------------------
# 知识库命令
# --------------------------------------------------------------------------

def cmd_kb(client, args):
    action = args.action
    if action == "list":
        own = normalize_kb_entries(client.get("/knowledge-bases"))
        entries = [dict(item, shared=False) for item in own]
        if args.shared:
            shared = normalize_kb_entries(client.get("/shared-knowledge-bases"))
            entries += [dict(item, shared=True) for item in shared]
        if args.quiet:
            for item in entries:
                tag = " [共享]" if item.get("shared") else ""
                print(f"{item.get('name')}\t{item.get('id')}{tag}")
            return
        emit(entries, args)

    elif action == "get":
        emit_data(client.get(f"/knowledge-bases/{resolve_kb_id(client, args.kb)}"), args)

    elif action == "create":
        config = json.loads(args.config_json) if args.config_json else {}
        config.setdefault("chunking_config", {
            "chunk_size": 1000,
            "chunk_overlap": 200,
            "separators": ["."],
            "enable_multimodal": True,
        })
        if args.embedding_model_id:
            config["embedding_model_id"] = args.embedding_model_id
        if args.summary_model_id:
            config["summary_model_id"] = args.summary_model_id
        body = {"name": args.name, "description": args.description or "", **config}
        emit_data(client.post("/knowledge-bases", body), args)

    elif action == "update":
        kb_id = resolve_kb_id(client, args.kb)
        body = {}
        if args.name:
            body["name"] = args.name
        if args.description is not None:
            body["description"] = args.description
        if args.config_json:
            body.update(json.loads(args.config_json))
        if not body:
            die("没有要更新的字段")
        emit_data(client.put(f"/knowledge-bases/{kb_id}", body), args)

    elif action == "delete":
        kb_id = resolve_kb_id(client, args.kb)
        require_yes(args, f"知识库 {kb_id}")
        emit_data(client.delete(f"/knowledge-bases/{kb_id}"), args)

    else:
        die(f"未知操作: {action}")


# --------------------------------------------------------------------------
# 检索
# --------------------------------------------------------------------------

def cmd_search(client, args):
    kb_id = resolve_kb_id(client, args.kb)
    body = {
        "query_text": args.query,
        "vector_threshold": args.vt,
        "keyword_threshold": args.kt,
        "match_count": args.top,
    }
    resp = client.request("POST", f"/knowledge-bases/{kb_id}/hybrid-search", body=body)
    data = resp.get("data", []) if isinstance(resp, dict) else resp
    if args.quiet:
        if not data:
            print("（无匹配结果）")
            return
        for idx, item in enumerate(data, 1):
            title = item.get("knowledge_title") or item.get("title") or "(无标题)"
            score = item.get("score", "")
            chunk = item.get("chunk_index", "")
            print(f"[{idx}] score={score}  {title} (chunk {chunk})")
            text = (item.get("content") or "").replace("\n", " ")
            print(text[:300])
            print()
        return
    emit(data, args)


# --------------------------------------------------------------------------
# 知识条目
# --------------------------------------------------------------------------

def _wait_primary_parse(client, knowledge_id: str, timeout: int = 180) -> str:
    """等待主解析阶段结束（离开 pending/processing），返回最后状态。

    目录归属会在解析过程中被重建的任务覆盖，因此落位必须等主解析完成。
    """
    deadline = time.time() + timeout
    status = ""
    while time.time() < deadline:
        try:
            data = client.get(f"/knowledge/{knowledge_id}").get("data") or {}
        except CliError:
            return status
        status = data.get("parse_status") or ""
        if status not in ("pending", "processing", "deleting"):
            return status
        time.sleep(3)
    return status


def _emit_created(client, resp, args, kb_id: str):
    """创建后一次性落位到 --folder 指定的目录，不做上传后再手动的二次移动。"""
    folder = getattr(args, "folder", None)
    data = resp.get("data") if isinstance(resp, dict) else None
    knowledge_id = data.get("id") if isinstance(data, dict) else None
    if not folder or not knowledge_id:
        emit_data(resp, args)
        return
    _wait_primary_parse(client, knowledge_id)
    client.post("/knowledge/folder", {
        "kb_id": kb_id,
        "knowledge_ids": [knowledge_id],
        "folder_path": folder,
    })
    emit_data(client.get(f"/knowledge/{knowledge_id}"), args)


def cmd_knowledge(client, args):
    action = args.action
    if action == "list":
        kb_id = resolve_kb_id(client, args.kb)
        params = {"page": args.page, "page_size": args.page_size}
        if args.folder is not None:
            params["folder_path"] = args.folder
        if args.folder_scope:
            params["folder_scope"] = args.folder_scope
        emit_data(client.get(f"/knowledge-bases/{kb_id}/knowledge", params=params), args)

    elif action == "get":
        emit_data(client.get(f"/knowledge/{args.knowledge_id}"), args)

    elif action == "add-text":
        kb_id = resolve_kb_id(client, args.kb)
        content = read_text_arg(args)
        body = {"title": args.title, "content": content, "status": args.status}
        if args.tag:
            body["tag_ids"] = args.tag
        _emit_created(client, client.post(f"/knowledge-bases/{kb_id}/knowledge/manual", body), args, kb_id)

    elif action == "add-file":
        kb_id = resolve_kb_id(client, args.kb)
        path = Path(args.file_path).expanduser()
        if not path.is_file():
            die(f"文件不存在: {path}")
        if not args.allow_any_path and not is_within(path, Path.cwd()):
            die(f"出于安全限制，只允许上传当前项目目录内的文件: {path}\n"
                f"如确需上传任意路径，加 --allow-any-path")
        content = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        display_name = args.name or path.name
        fields = {"enable_multimodel": "true" if not args.no_multimodal else "false"}
        if args.name:
            fields["fileName"] = args.name
        resp = client.request(
            "POST",
            f"/knowledge-bases/{kb_id}/knowledge/file",
            files={"fields": fields, "files": {"file": (display_name, content, ctype)}},
            timeout=max(client.timeout, 300),
        )
        if isinstance(resp, dict) and resp.get("success") is False:
            raise CliError(_format_api_error(resp))
        _emit_created(client, resp, args, kb_id)

    elif action == "add-url":
        kb_id = resolve_kb_id(client, args.kb)
        body = {"url": args.url, "enable_multimodel": not args.no_multimodal}
        _emit_created(client, client.post(f"/knowledge-bases/{kb_id}/knowledge/url", body), args, kb_id)

    elif action == "update":
        content = read_text_arg(args)
        body = {"title": args.title or "", "content": content, "status": args.status}
        emit_data(client.put(f"/knowledge/manual/{args.knowledge_id}", body), args)

    elif action == "delete":
        require_yes(args, f"知识条目 {args.knowledge_id}")
        emit_data(client.delete(f"/knowledge/{args.knowledge_id}"), args)

    else:
        die(f"未知操作: {action}")


def cmd_chunk(client, args):
    if args.action == "list":
        emit_data(client.get(f"/chunks/{args.knowledge_id}",
                            params={"page": args.page, "page_size": args.page_size}), args)
    elif args.action == "delete":
        require_yes(args, f"分块 {args.chunk_id}")
        emit_data(client.delete(f"/chunks/{args.knowledge_id}/{args.chunk_id}"), args)
    else:
        die(f"未知操作: {args.action}")


# --------------------------------------------------------------------------
# Wiki
# --------------------------------------------------------------------------

def cmd_wiki(client, args):
    kb_id = resolve_kb_id(client, args.kb)
    if args.action == "search":
        resp = client.get(f"/knowledgebase/{kb_id}/wiki/search",
                          params={"q": args.query, "limit": args.limit})
        emit_data(resp, args)
    elif args.action == "index":
        resp = client.get(f"/knowledgebase/{kb_id}/wiki/index", params={"limit": args.limit})
        emit_data(resp, args)
    elif args.action == "read":
        emit_data(client.get(f"/knowledgebase/{kb_id}/wiki/pages/{args.slug}"), args)
    else:
        die(f"未知操作: {args.action}")


# --------------------------------------------------------------------------
# 会话与问答
# --------------------------------------------------------------------------

def create_session(client, kb_id: str, args) -> str:
    strategy = {
        "max_rounds": getattr(args, "max_rounds", 5),
        "enable_rewrite": not getattr(args, "no_rewrite", False),
        "fallback_strategy": "FIXED_RESPONSE",
        "fallback_response": getattr(args, "fallback_response",
                                     "Sorry, I cannot answer this question."),
        "embedding_top_k": 10,
        "keyword_threshold": 0.5,
        "vector_threshold": 0.7,
        "summary_model_id": getattr(args, "summary_model_id", "") or "",
    }
    body = {"knowledge_base_id": kb_id, "session_strategy": strategy}
    if getattr(args, "title", ""):
        body["title"] = args.title
    if getattr(args, "description", ""):
        body["description"] = args.description
    resp = client.post("/sessions", body)
    data = resp.get("data") if isinstance(resp, dict) else None
    sid = (data or {}).get("id") if isinstance(data, dict) else None
    if not sid:
        die(f"创建会话失败: {json.dumps(resp, ensure_ascii=False)[:300]}")
    return sid


def cmd_session(client, args):
    action = args.action
    if action == "create":
        kb_id = resolve_kb_id(client, args.kb)
        emit_data(client.post("/sessions", _session_body(kb_id, args)), args)
    elif action == "list":
        emit_data(client.get("/sessions", params={"page": args.page, "page_size": args.page_size}), args)
    elif action == "get":
        emit_data(client.get(f"/sessions/{args.session_id}"), args)
    elif action == "delete":
        require_yes(args, f"会话 {args.session_id}")
        emit_data(client.delete(f"/sessions/{args.session_id}"), args)
    else:
        die(f"未知操作: {action}")


def _session_body(kb_id: str, args) -> dict:
    strategy = {
        "max_rounds": args.max_rounds,
        "enable_rewrite": not args.no_rewrite,
        "fallback_strategy": "FIXED_RESPONSE",
        "fallback_response": args.fallback_response,
        "embedding_top_k": 10,
        "keyword_threshold": 0.5,
        "vector_threshold": 0.7,
        "summary_model_id": args.summary_model_id or "",
    }
    body = {"knowledge_base_id": kb_id, "session_strategy": strategy}
    if args.title:
        body["title"] = args.title
    if args.description:
        body["description"] = args.description
    return body


def cmd_chat(client, args):
    if args.action == "ask":
        if not args.kb:
            die("chat ask 需要 --kb（可重复指定多个知识库）")
        kb_ids = [resolve_kb_id(client, k) for k in args.kb]
        session_id = args.session
        if not session_id or session_id == "auto":
            session_id = create_session(client, kb_ids[0], args)
        body = {"query": args.query, "channel": "api", "knowledge_base_ids": kb_ids}
        if args.web:
            body["web_search_enabled"] = True
        result = client.consume_sse(f"/knowledge-chat/{session_id}", body,
                                    timeout=client.chat_timeout)
        result["session_id"] = session_id
        if args.quiet:
            print(result["answer"])
            return
        emit(result, args)

    elif args.action == "ask-agent":
        agent_id = resolve_agent_id(client, args.agent)
        kb_ids = [resolve_kb_id(client, k) for k in args.kb] if args.kb else []
        if not kb_ids:
            _agent_kb_preflight(client, agent_id, args.agent)
        session_id = args.session
        if not session_id or session_id == "auto":
            session_kb = kb_ids[0] if kb_ids else _first_kb_id(client)
            session_id = create_session(client, session_kb, args)
        body = {"query": args.query, "agent_id": agent_id, "channel": "api"}
        if kb_ids:
            body["knowledge_base_ids"] = kb_ids
        if args.web:
            body["web_search_enabled"] = True
        result = client.consume_sse(f"/agent-chat/{session_id}", body,
                                    timeout=client.chat_timeout)
        result["session_id"] = session_id
        if args.quiet:
            print(result["answer"])
            return
        emit(result, args)
    else:
        die(f"未知操作: {args.action}")


def _first_kb_id(client) -> str:
    entries = normalize_kb_entries(client.get("/knowledge-bases"))
    if not entries:
        entries = normalize_kb_entries(client.get("/shared-knowledge-bases"))
    if not entries:
        die("当前租户没有任何知识库，无法为会话指定知识库")
    return entries[0]["id"]


def _agent_kb_preflight(client, agent_id: str, agent_label: str) -> None:
    try:
        info = client.get(f"/agents/{agent_id}")
        cfg = (info.get("data") or info).get("config") or {}
        mode = cfg.get("kb_selection_mode", "selected")
        built_in = cfg.get("knowledge_bases") or []
        needs_kbs = mode == "none" or (mode in ("selected", "") and not built_in)
        if not needs_kbs:
            return
        all_kbs = normalize_kb_entries(client.get("/knowledge-bases")) + \
            normalize_kb_entries(client.get("/shared-knowledge-bases"))
        seen, unique = set(), []
        for item in all_kbs:
            if item.get("id") and item["id"] not in seen:
                seen.add(item["id"])
                unique.append(item)
        summary = ", ".join(f"{i.get('name')} ({i.get('id')})" for i in unique[:10])
        die(f"Agent {agent_label!r} 的 kb_selection_mode={mode!r} 且没有内置知识库，"
            f"必须用 --kb 指定。可用知识库: [{summary}]")
    except CliError:
        raise
    except Exception as exc:  # 预检失败不阻断
        print(f"[warn] Agent 预检失败（忽略）: {exc}", file=sys.stderr)


# --------------------------------------------------------------------------
# Agent / 模型 / 租户
# --------------------------------------------------------------------------

def cmd_agent(client, args):
    if args.action == "list":
        emit_data(client.get("/agents", params={"page": args.page, "page_size": args.page_size}), args)
    elif args.action == "get":
        emit_data(client.get(f"/agents/{resolve_agent_id(client, args.agent)}"), args)
    else:
        die(f"未知操作: {args.action}")


def cmd_model(client, args):
    if args.action == "list":
        emit_data(client.get("/models"), args)
    elif args.action == "get":
        emit_data(client.get(f"/models/{args.model_id}"), args)
    elif args.action == "create":
        params = json.loads(args.parameters) if args.parameters else {}
        body = {
            "name": args.name,
            "type": args.type,
            "source": args.source,
            "description": args.description or "",
            "parameters": params,
            "is_default": args.default,
        }
        emit_data(client.post("/models", body), args)
    else:
        die(f"未知操作: {args.action}")


def cmd_tenant(client, args):
    if args.action == "list":
        emit_data(client.get("/tenants"), args)
    elif args.action == "get":
        emit_data(client.get(f"/tenants/{args.tenant_id}"), args)
    elif args.action == "create":
        engines = json.loads(args.retriever_engines) if args.retriever_engines else {
            "engines": [
                {"retriever_type": "keywords", "retriever_engine_type": "postgres"},
                {"retriever_type": "vector", "retriever_engine_type": "postgres"},
            ]
        }
        body = {
            "name": args.name,
            "description": args.description or "",
            "business": args.business or "",
            "retriever_engines": engines,
        }
        emit_data(client.post("/tenants", body), args)
    else:
        die(f"未知操作: {args.action}")


# --------------------------------------------------------------------------
# 本地同步（.kb）
# --------------------------------------------------------------------------

def find_kb_dir() -> Path:
    current = Path.cwd()
    for path in (current, *current.parents):
        if (path / ".kb" / "kb.env").is_file():
            return path / ".kb"
    die("未找到 .kb/kb.env，请先执行: weknora.py sync init <知识库名称|ID>")


def load_kb_env(kb_dir: Path) -> dict:
    env = read_env_file(kb_dir / "kb.env")
    if not env.get("KB_ID"):
        die(f"{kb_dir / 'kb.env'} 中缺少 KB_ID")
    return env


def manifest_path(kb_dir: Path) -> Path:
    path = kb_dir / ".sync" / "manifest.tsv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    return path


def read_manifest(path: Path) -> dict:
    out = {}
    if not path.is_file():
        return out
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 4 and parts[0]:
                out[parts[0]] = {
                    "id": parts[1],
                    "hash": parts[2],
                    "version": parts[3],
                    "synced_at": parts[4] if len(parts) > 4 else "",
                }
    return out


def write_manifest(path: Path, manifest: dict) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        for rel, item in sorted(manifest.items()):
            fh.write("\t".join([rel, item["id"], item["hash"], item["version"],
                                item.get("synced_at", "")]) + "\n")
    os.replace(tmp, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def list_md_files(kb_dir: Path) -> list:
    return sorted(
        str(p.relative_to(kb_dir)).replace("\\", "/")
        for p in kb_dir.rglob("*.md")
        if ".sync" not in p.relative_to(kb_dir).parts
    )


def backup_dir(kb_dir: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    path = kb_dir / ".sync" / "backups" / stamp
    path.mkdir(parents=True, exist_ok=True)
    return path


def remote_knowledge(client: Client, knowledge_id: str) -> dict:
    resp = client.get(f"/knowledge/{knowledge_id}")
    return resp.get("data") or {} if isinstance(resp, dict) else {}


def remote_content(client: Client, knowledge_id: str) -> str:
    return (remote_knowledge(client, knowledge_id).get("metadata") or {}).get("content", "") or ""


def remote_version(client: Client, knowledge_id: str) -> str:
    meta = remote_knowledge(client, knowledge_id).get("metadata") or {}
    return str(meta.get("version", ""))


def move_to_folder(client: Client, kb_id: str, rel: str, knowledge_id: str) -> None:
    folder = Path(rel).parent.as_posix()
    if folder in ("", "."):
        return
    try:
        client.post("/knowledge/folder", {
            "kb_id": kb_id,
            "knowledge_ids": [knowledge_id],
            "folder_path": folder,
        })
    except CliError:
        pass


def wait_parsed(client: Client, knowledge_id: str, attempts: int = 20) -> None:
    for _ in range(attempts):
        try:
            status = remote_knowledge(client, knowledge_id).get("parse_status", "")
        except CliError:
            return
        if status in ("completed", "failed", ""):
            return
        time.sleep(2)


def cmd_sync(client, args):
    action = args.action
    if action == "init":
        kb_dir = Path.cwd() / ".kb"
        for sub in ("00-项目归纳", "10-需求/PRD", "10-需求/原型", "20-功能点",
                    "30-技术方案", "40-执行计划", "50-项目记忆",
                    ".sync/backups", ".sync/conflicts"):
            (kb_dir / sub).mkdir(parents=True, exist_ok=True)
        kb_id = resolve_kb_id(client, args.kb)
        (kb_dir / "kb.env").write_text(
            f'KB_ID="{kb_id}"\nKB_NAME="{args.name or args.kb}"\n', encoding="utf-8")
        manifest_path(kb_dir)
        index = kb_dir / "index.md"
        if not index.exists():
            index.write_text(
                "# 知识库索引\n\n> 由 weknora.py sync index 自动重建；此线以下可人工批注。\n\n---\n",
                encoding="utf-8")
        print(f"已初始化 {kb_dir} (KB_ID={kb_id})")
        return

    kb_dir = find_kb_dir()
    kb_env = load_kb_env(kb_dir)
    kb_id = kb_env["KB_ID"]
    man_path = manifest_path(kb_dir)
    manifest = read_manifest(man_path)

    if action == "index":
        lines = ["# 知识库索引", "", f"> 生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}", "", "---", ""]
        for rel in list_md_files(kb_dir):
            lines.append(f"- [{rel}]({rel})")
        old = (kb_dir / "index.md").read_text(encoding="utf-8") if (kb_dir / "index.md").exists() else ""
        if "\n---\n" in old:
            annotation = old.split("\n---\n", 1)[1]
            if annotation.strip():
                lines += ["", "---", annotation.lstrip("\n")]
        (kb_dir / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"已重建 {kb_dir / 'index.md'}")
        return

    if action == "status":
        print(f"{'FILE':<45} STATE")
        for rel in list_md_files(kb_dir):
            local_hash = sha256_file(kb_dir / rel)
            item = manifest.get(rel)
            if not item:
                state = "new(待推送)"
            elif local_hash == item["hash"]:
                state = "clean"
            else:
                state = "modified(待推送)"
            if args.remote and item:
                try:
                    rver = remote_version(client, item["id"])
                except CliError:
                    rver = ""
                if not rver:
                    state += " + remote-missing(远端已删?)"
                elif rver != item["version"]:
                    state = "remote-changed(待拉取)" if state == "clean" else "CONFLICT(双侧已改)"
            print(f"{rel:<45} {state}")
        for rel in manifest:
            if not (kb_dir / rel).is_file():
                print(f"{rel:<45} deleted-locally(本地已删)")
        return

    if action == "push":
        batch = None
        created = updated = skipped = conflicted = failed = 0
        for rel in list_md_files(kb_dir):
            if args.path and rel != args.path.replace("\\", "/"):
                continue
            file_path = kb_dir / rel
            local_hash = sha256_file(file_path)
            item = manifest.get(rel)
            if item and local_hash == item["hash"]:
                skipped += 1
                continue
            content = file_path.read_text(encoding="utf-8")
            if item:
                try:
                    rver = remote_version(client, item["id"])
                except CliError:
                    rver = ""
                if rver and rver != item["version"] and not args.force:
                    batch = batch or backup_dir(kb_dir)
                    conflict_dir = kb_dir / ".sync" / "conflicts" / Path(rel).parent
                    conflict_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        (conflict_dir / (Path(rel).name + ".remote.md")).write_text(
                            remote_content(client, item["id"]), encoding="utf-8")
                    except CliError:
                        pass
                    print(f"CONFLICT: {rel} (远端 version {rver} != 记录 {item['version']})；"
                          f"远端已留档至 .sync/conflicts/")
                    conflicted += 1
                    continue
                batch = batch or backup_dir(kb_dir)
                (batch / Path(rel).parent).mkdir(parents=True, exist_ok=True)
                try:
                    (batch / (rel + ".remote.md")).write_text(
                        remote_content(client, item["id"]), encoding="utf-8")
                except CliError:
                    pass
                try:
                    resp = client.put(f"/knowledge/manual/{item['id']}",
                                      {"title": rel, "content": content, "status": "publish"})
                    new_ver = str(((resp.get("data") or {}).get("metadata") or {}).get("version", ""))
                    if not new_ver:
                        raise CliError("更新后未返回 version")
                    try:
                        client.post(f"/knowledge/{item['id']}/reparse", {})
                        wait_parsed(client, item["id"])
                    except CliError:
                        pass
                    move_to_folder(client, kb_id, rel, item["id"])
                    manifest[rel] = {"id": item["id"], "hash": local_hash,
                                     "version": new_ver, "synced_at": _now()}
                    print(f"UPDATED: {rel} (v{item['version']} -> v{new_ver})")
                    updated += 1
                except CliError as exc:
                    print(f"FAILED: {rel} -> {exc}")
                    failed += 1
            else:
                try:
                    resp = client.post(f"/knowledge-bases/{kb_id}/knowledge/manual",
                                       {"title": rel, "content": content, "status": "publish"})
                    data = resp.get("data") or {}
                    kid = data.get("id")
                    ver = str((data.get("metadata") or {}).get("version", "1"))
                    if not kid:
                        raise CliError(f"创建未返回 id: {json.dumps(resp, ensure_ascii=False)[:200]}")
                    try:
                        client.post(f"/knowledge/{kid}/reparse", {})
                        wait_parsed(client, kid)
                    except CliError:
                        pass
                    move_to_folder(client, kb_id, rel, kid)
                    manifest[rel] = {"id": kid, "hash": local_hash,
                                     "version": ver, "synced_at": _now()}
                    print(f"CREATED: {rel} (id={kid})")
                    created += 1
                except CliError as exc:
                    print(f"FAILED: {rel} -> {exc}")
                    failed += 1
            write_manifest(man_path, manifest)
        if batch:
            (batch / "_manifest.txt").write_text(
                f"op=push\ntime={_now()}\n", encoding="utf-8")
        print(f"--- push 汇总: created={created} updated={updated} skipped={skipped} "
              f"conflict={conflicted} failed={failed}" + (f" backup={batch}" if batch else ""))
        return

    if action == "pull":
        target = args.path
        if not target:
            die("请指定要拉取的路径，或使用 all")
        pulled = conflicted = failed = 0
        batch = None
        for rel, item in list(manifest.items()):
            if target != "all" and target.replace("\\", "/") != rel:
                continue
            try:
                content = remote_content(client, item["id"])
                rver = remote_version(client, item["id"])
            except CliError:
                print(f"FAILED: {rel} 远端不存在或已删除")
                failed += 1
                continue
            if not rver:
                print(f"FAILED: {rel} 远端不存在或已删除")
                failed += 1
                continue
            local_path = kb_dir / rel
            if local_path.is_file():
                local_hash = sha256_file(local_path)
                if local_hash != item["hash"] and not args.force:
                    conflict_dir = kb_dir / ".sync" / "conflicts" / local_path.parent.relative_to(kb_dir)
                    conflict_dir.mkdir(parents=True, exist_ok=True)
                    (conflict_dir / (local_path.name + ".remote.md")).write_text(content, encoding="utf-8")
                    print(f"CONFLICT: {rel} 本地已修改；远端版本已存至 .sync/conflicts/")
                    conflicted += 1
                    continue
                batch = batch or backup_dir(kb_dir)
                (batch / local_path.parent.relative_to(kb_dir)).mkdir(parents=True, exist_ok=True)
                (batch / (rel + ".local.md")).write_text(local_path.read_text(encoding="utf-8"),
                                                        encoding="utf-8")
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_text(content, encoding="utf-8")
            manifest[rel] = {"id": item["id"], "hash": sha256_file(local_path),
                             "version": rver, "synced_at": _now()}
            write_manifest(man_path, manifest)
            print(f"PULLED: {rel} (v{rver})")
            pulled += 1
        if batch:
            (batch / "_manifest.txt").write_text(f"op=pull\ntime={_now()}\n", encoding="utf-8")
        print(f"--- pull 汇总: pulled={pulled} conflict={conflicted} failed={failed}")
        return

    die(f"未知操作: {action}")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# --------------------------------------------------------------------------
# 配置命令
# --------------------------------------------------------------------------

def cmd_config(args):
    action = args.action
    if action == "path":
        print(resolve_env_path(args))
        return
    if action == "init":
        if SKILL_ENV_FILE.is_file() and not getattr(args, "force", False):
            raise CliError(f"配置文件已存在: {SKILL_ENV_FILE}\n如需覆盖请加 --force")
        SKILL_ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
        SKILL_ENV_FILE.write_text(ENV_TEMPLATE, encoding="utf-8")
        try:
            SKILL_ENV_FILE.chmod(0o600)
        except OSError:
            pass
        print(f"已生成配置文件: {SKILL_ENV_FILE}")
        print("请填入 WEKNORA_API_KEY；切换测试环境或服务地址变更时同样修改此文件。")
        return

    settings = load_settings(args, require_key=False)
    values = settings["values"]
    origins = settings["origins"]
    print(f"技能目录: {SKILL_DIR}")
    print("配置文件（优先级从高到低，空值不覆盖）:")
    for path in env_file_paths():
        state = "存在" if path.is_file() else "缺失"
        print(f"  [{state}] {path}")
    print(f"服务地址: {settings['base_url']}  ({origins.get('WEKNORA_BASE_URL', '默认值')})")
    print(f"API Key: {mask_secret(settings['api_key'])}  ({origins.get('WEKNORA_API_KEY', '未配置')})")
    print(f"默认知识库: {values.get('WEKNORA_KB_ID') or '(未设置，命令需显式传 --kb)'}")
    print(f"请求超时: {settings['timeout']}s   RAG 问答超时: {settings['chat_timeout']}s"
          f"   SSL 校验: {'开启' if settings['verify_ssl'] else '关闭'}")
    print(f"默认配置文件位置: {SKILL_ENV_FILE}")
    if not SKILL_ENV_FILE.is_file():
        print("提示: 配置文件尚未创建，执行 weknora.py config init 生成模板后再填入 WEKNORA_API_KEY")
    elif not values.get("WEKNORA_API_KEY"):
        print(f"提示: 请在 {SKILL_ENV_FILE} 填入 WEKNORA_API_KEY；"
              "切换测试环境或服务地址变更时也修改该文件")


# --------------------------------------------------------------------------
# 自检
# --------------------------------------------------------------------------

def cmd_selftest(client, args):
    print(f"[INFO] 服务地址: {client.base_url}")
    print(f"[INFO] 配置文件: {getattr(args, 'config_path', '')}")
    checks = [
        ("知识库列表", lambda: client.get("/knowledge-bases")),
        ("共享知识库", lambda: client.get("/shared-knowledge-bases")),
        ("模型列表", lambda: client.get("/models")),
        ("Agent 列表", lambda: client.get("/agents", params={"page": 1, "page_size": 1})),
        ("会话列表", lambda: client.get("/sessions", params={"page": 1, "page_size": 1})),
        ("租户列表", lambda: client.get("/tenants")),
    ]
    ok = skipped = failed = 0
    for name, fn in checks:
        try:
            resp = fn()
            count = len(resp.get("data") or []) if isinstance(resp, dict) and isinstance(resp.get("data"), list) else "-"
            print(f"[PASS] {name}  (data={count})")
            ok += 1
        except CliError as exc:
            message = str(exc)
            if "403" in message or "Forbidden" in message:
                print(f"[SKIP] {name}: 当前 API Key 无此权限")
                skipped += 1
            else:
                print(f"[FAIL] {name}: {message}")
                failed += 1
    print(f"--- {ok} 通过, {skipped} 跳过, {failed} 失败")
    if failed:
        raise CliError("自检存在失败项", code=1)


# --------------------------------------------------------------------------
# 参数解析
# --------------------------------------------------------------------------

def _common_session_args(p):
    p.add_argument("--max-rounds", type=int, default=5)
    p.add_argument("--no-rewrite", action="store_true")
    p.add_argument("--fallback-response", default="Sorry, I cannot answer this question.")
    p.add_argument("--summary-model-id", default="")
    p.add_argument("--title", default="")
    p.add_argument("--description", default="")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="weknora.py",
        description="WeKnora 知识库命令行客户端（覆盖 MCP 全部能力 + 本地同步）",
        epilog="全局选项需放在子命令之前，例如: weknora.py --config .weknora.env kb list",
    )
    parser.add_argument("--version", action="version", version=f"weknora-cli {VERSION}")
    parser.add_argument("--config", help="配置文件路径（最高优先级，默认取技能目录 .weknora.env）")
    parser.add_argument("--base-url", help="WeKnora API 地址")
    parser.add_argument("--api-key", help="WeKnora API Key")
    parser.add_argument("--timeout", type=int, help="请求超时秒数")
    parser.add_argument("--insecure", action="store_true", help="跳过 SSL 证书校验")
    parser.add_argument("--raw", action="store_true", help="紧凑 JSON 输出")
    parser.add_argument("--quiet", "-q", action="store_true", help="人类可读的简短输出")
    parser.add_argument("--verbose", "-v", action="store_true", help="打印请求方法/路径")

    sub = parser.add_subparsers(dest="command", required=True)

    # kb
    p = sub.add_parser("kb", help="知识库管理")
    sp = p.add_subparsers(dest="action", required=True)
    q = sp.add_parser("list", help="列出知识库")
    q.add_argument("--shared", action="store_true", help="同时列出共享知识库")
    q = sp.add_parser("get", help="知识库详情")
    q.add_argument("kb")
    q = sp.add_parser("create", help="创建知识库")
    q.add_argument("name")
    q.add_argument("--description", default="")
    q.add_argument("--embedding-model-id", default="")
    q.add_argument("--summary-model-id", default="")
    q.add_argument("--config-json", help="额外配置 JSON")
    q = sp.add_parser("update", help="更新知识库")
    q.add_argument("kb")
    q.add_argument("--name")
    q.add_argument("--description")
    q.add_argument("--config-json", help="额外配置 JSON")
    q = sp.add_parser("delete", help="删除知识库")
    q.add_argument("kb")
    q.add_argument("--yes", action="store_true")

    # search
    q = sub.add_parser("search", help="混合检索（向量 + 关键词）")
    q.add_argument("query")
    q.add_argument("--kb", help="知识库名称或 UUID，缺省用 WEKNORA_KB_ID")
    q.add_argument("--top", type=int, default=5, help="返回条数，默认 5")
    q.add_argument("--vt", type=float, default=0.5, help="向量阈值，默认 0.5")
    q.add_argument("--kt", type=float, default=0.3, help="关键词阈值，默认 0.3")

    # knowledge
    p = sub.add_parser("knowledge", help="知识条目管理")
    sp = p.add_subparsers(dest="action", required=True)
    q = sp.add_parser("list", help="列出条目")
    q.add_argument("--kb", default=None, help="知识库名称或 UUID，缺省用 WEKNORA_KB_ID")
    q.add_argument("--page", type=int, default=1)
    q.add_argument("--page-size", type=int, default=20)
    q.add_argument("--folder", help="限定文件夹；空字符串表示根目录")
    q.add_argument("--folder-scope", default="")
    q = sp.add_parser("get", help="条目详情")
    q.add_argument("knowledge_id")
    q = sp.add_parser("add-text", help="以 Markdown 文本创建条目")
    q.add_argument("--kb", default=None, help="知识库名称或 UUID，缺省用 WEKNORA_KB_ID")
    q.add_argument("--title", required=True)
    q.add_argument("--file", help="从文件读取内容")
    q.add_argument("--content", help="直接传入内容")
    q.add_argument("--status", default="publish", choices=["publish", "draft"])
    q.add_argument("--tag", action="append", help="tag id，可重复")
    q.add_argument("--folder", help="创建时直接落入的目录（先定目录，避免二次移动）")
    q = sp.add_parser("add-file", help="上传本地文件")
    q.add_argument("--kb", default=None, help="知识库名称或 UUID，缺省用 WEKNORA_KB_ID")
    q.add_argument("file_path")
    q.add_argument("--name", help="上传后的显示名，可带路径前缀，如 docs/x.pdf")
    q.add_argument("--no-multimodal", action="store_true")
    q.add_argument("--allow-any-path", action="store_true", help="允许上传项目目录外的文件")
    q.add_argument("--folder", help="创建时直接落入的目录（先定目录，避免二次移动）")
    q = sp.add_parser("add-url", help="从 URL 导入")
    q.add_argument("--kb", default=None, help="知识库名称或 UUID，缺省用 WEKNORA_KB_ID")
    q.add_argument("url")
    q.add_argument("--no-multimodal", action="store_true")
    q.add_argument("--folder", help="创建时直接落入的目录（先定目录，避免二次移动）")
    q = sp.add_parser("update", help="更新 manual 条目")
    q.add_argument("knowledge_id")
    q.add_argument("--file")
    q.add_argument("--content")
    q.add_argument("--title", default="")
    q.add_argument("--status", default="publish", choices=["publish", "draft"])
    q = sp.add_parser("delete", help="删除条目")
    q.add_argument("knowledge_id")
    q.add_argument("--yes", action="store_true")

    # chunk
    p = sub.add_parser("chunk", help="分块管理")
    sp = p.add_subparsers(dest="action", required=True)
    q = sp.add_parser("list", help="列出分块")
    q.add_argument("knowledge_id")
    q.add_argument("--page", type=int, default=1)
    q.add_argument("--page-size", type=int, default=20)
    q = sp.add_parser("delete", help="删除分块")
    q.add_argument("knowledge_id")
    q.add_argument("chunk_id")
    q.add_argument("--yes", action="store_true")

    # wiki
    p = sub.add_parser("wiki", help="Wiki 检索与阅读")
    sp = p.add_subparsers(dest="action", required=True)
    q = sp.add_parser("search", help="全文搜索 Wiki 页面")
    q.add_argument("query")
    q.add_argument("--kb", default=None, help="知识库名称或 UUID，缺省用 WEKNORA_KB_ID")
    q.add_argument("--limit", type=int, default=10)
    q = sp.add_parser("index", help="Wiki 目录视图")
    q.add_argument("--kb", default=None, help="知识库名称或 UUID，缺省用 WEKNORA_KB_ID")
    q.add_argument("--limit", type=int, default=50)
    q = sp.add_parser("read", help="按 slug 读取 Wiki 页面")
    q.add_argument("slug")
    q.add_argument("--kb", default=None, help="知识库名称或 UUID，缺省用 WEKNORA_KB_ID")

    # chat
    p = sub.add_parser("chat", help="RAG 问答")
    sp = p.add_subparsers(dest="action", required=True)
    q = sp.add_parser("ask", help="知识库问答（RAG）")
    q.add_argument("query")
    q.add_argument("--kb", action="append", default=[], help="知识库名称/ID，可重复；缺省用 WEKNORA_KB_ID")
    q.add_argument("--session", help="会话 ID；auto 或不填则自动创建")
    q.add_argument("--web", action="store_true", help="启用联网搜索")
    _common_session_args(q)
    q = sp.add_parser("ask-agent", help="Agent 问答（可调用工具）")
    q.add_argument("query")
    q.add_argument("--agent", required=True, help="Agent 名称或 UUID")
    q.add_argument("--kb", action="append", default=[], help="知识库名称/ID，可重复")
    q.add_argument("--session", help="会话 ID；auto 或不填则自动创建")
    q.add_argument("--web", action="store_true")
    _common_session_args(q)

    # session
    p = sub.add_parser("session", help="会话管理")
    sp = p.add_subparsers(dest="action", required=True)
    q = sp.add_parser("create")
    q.add_argument("--kb", default=None, help="知识库名称或 UUID，缺省用 WEKNORA_KB_ID")
    _common_session_args(q)
    q = sp.add_parser("list")
    q.add_argument("--page", type=int, default=1)
    q.add_argument("--page-size", type=int, default=20)
    q = sp.add_parser("get")
    q.add_argument("session_id")
    q = sp.add_parser("delete")
    q.add_argument("session_id")
    q.add_argument("--yes", action="store_true")

    # agent
    p = sub.add_parser("agent", help="Agent 查询")
    sp = p.add_subparsers(dest="action", required=True)
    q = sp.add_parser("list")
    q.add_argument("--page", type=int, default=1)
    q.add_argument("--page-size", type=int, default=50)
    q = sp.add_parser("get")
    q.add_argument("agent")

    # model
    p = sub.add_parser("model", help="模型管理")
    sp = p.add_subparsers(dest="action", required=True)
    sp.add_parser("list")
    q = sp.add_parser("get")
    q.add_argument("model_id")
    q = sp.add_parser("create")
    q.add_argument("name")
    q.add_argument("--type", required=True, choices=["KnowledgeQA", "Embedding", "Rerank"])
    q.add_argument("--source", default="local")
    q.add_argument("--description", default="")
    q.add_argument("--parameters", help="参数 JSON")
    q.add_argument("--default", action="store_true")

    # tenant
    p = sub.add_parser("tenant", help="租户管理")
    sp = p.add_subparsers(dest="action", required=True)
    sp.add_parser("list")
    q = sp.add_parser("get")
    q.add_argument("tenant_id")
    q = sp.add_parser("create")
    q.add_argument("name")
    q.add_argument("--description", default="")
    q.add_argument("--business", default="")
    q.add_argument("--retriever-engines", help="检索引擎配置 JSON")

    # sync
    p = sub.add_parser("sync", help="本地 .kb 目录同步")
    sp = p.add_subparsers(dest="action", required=True)
    q = sp.add_parser("init", help="初始化 .kb 目录")
    q.add_argument("kb", help="知识库名称或 UUID")
    q.add_argument("--name", help="知识库显示名")
    q = sp.add_parser("status", help="本地/远端状态比对")
    q.add_argument("--remote", action="store_true", help="同时检查远端版本")
    sp.add_parser("index", help="重建 index.md")
    q = sp.add_parser("push", help="推送本地变更")
    q.add_argument("path", nargs="?", help="只推送指定相对路径")
    q.add_argument("--force", action="store_true", help="冲突时以本地覆盖")
    q = sp.add_parser("pull", help="拉取远端内容")
    q.add_argument("path", help="相对路径或 all")
    q.add_argument("--force", action="store_true", help="冲突时以远端覆盖")

    # config
    p = sub.add_parser("config", help="查看/初始化技能配置文件")
    sp = p.add_subparsers(dest="action", required=True)
    sp.add_parser("show", help="显示配置来源与当前生效值")
    sp.add_parser("path", help="输出当前生效配置文件路径")
    q = sp.add_parser("init", help="在技能目录生成 .weknora.env 模板")
    q.add_argument("--force", action="store_true", help="覆盖已存在的文件")

    # selftest
    sub.add_parser("selftest", help="连通性与权限自检")

    return parser


GLOBAL_OPTIONS_WITH_VALUE = {"--config", "--base-url", "--api-key", "--timeout"}
GLOBAL_OPTIONS_FLAG = {"--raw", "--quiet", "-q", "--verbose", "-v", "--insecure"}


def hoist_global_options(argv: list) -> list:
    """允许全局选项出现在子命令之后，统一挪到最前面。"""
    hoisted, rest = [], []
    i = 0
    while i < len(argv):
        item = argv[i]
        if item in GLOBAL_OPTIONS_WITH_VALUE:
            hoisted.append(item)
            if i + 1 < len(argv):
                hoisted.append(argv[i + 1])
                i += 2
                continue
        elif item in GLOBAL_OPTIONS_FLAG:
            hoisted.append(item)
        elif any(item.startswith(opt + "=") for opt in GLOBAL_OPTIONS_WITH_VALUE):
            hoisted.append(item)
        else:
            rest.append(item)
        i += 1
    return hoisted + rest


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    argv = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(hoist_global_options(argv))

    try:
        if args.command == "config":
            cmd_config(args)
            return 0
        settings = load_settings(args)
        args.config_path = settings["config_path"]
        default_kb = settings.get("default_kb") or ""
        if default_kb:
            current_kb = getattr(args, "kb", None)
            if isinstance(current_kb, list):
                if not current_kb:
                    args.kb = [default_kb]
            elif not current_kb:
                args.kb = default_kb
        client = Client(
            settings["base_url"],
            settings["api_key"],
            timeout=settings["timeout"],
            chat_timeout=settings["chat_timeout"],
            verify_ssl=settings["verify_ssl"],
            verbose=args.verbose,
        )
        handlers = {
            "kb": cmd_kb,
            "search": cmd_search,
            "knowledge": cmd_knowledge,
            "chunk": cmd_chunk,
            "wiki": cmd_wiki,
            "chat": cmd_chat,
            "session": cmd_session,
            "agent": cmd_agent,
            "model": cmd_model,
            "tenant": cmd_tenant,
            "sync": cmd_sync,
            "config": cmd_config,
            "selftest": cmd_selftest,
        }
        handlers[args.command](client, args)
        return 0
    except CliError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exc.code
    except TimeoutError as exc:
        print(
            "ERROR: 请求超时（普通请求调 WEKNORA_TIMEOUT，RAG 问答调 WEKNORA_CHAT_TIMEOUT）。"
            f"详情: {exc}",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        print("已中断", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
