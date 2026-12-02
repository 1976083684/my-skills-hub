#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Harness 与 WeKnora 知识库的最小沉淀闭环。

依赖同级 weknora-cli 的客户端与配置，不重复实现鉴权。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
WEKNORA_DIR = SKILL_DIR.parent / "weknora-cli"
if str(WEKNORA_DIR) not in sys.path:
    sys.path.insert(0, str(WEKNORA_DIR))

import weknora as wk  # noqa: E402

REQUIRED_META = ("title", "author", "submitter", "created_at", "updated_at", "status")
INFO_LABELS = ("文档标题", "作者", "提交人", "创建时间", "最后更新时间", "文档状态")
CONFIG_PATH = SKILL_DIR / "config.json"


def load_policy():
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        types = config["document_types"]
        if not isinstance(types, dict) or not types:
            raise ValueError("document_types 必须为非空对象")
        for key, item in types.items():
            if not isinstance(item, dict) or not item.get("label") or not item.get("template"):
                raise ValueError(f"类型 {key} 缺少 label 或 template")
            template = (SKILL_DIR / item["template"]).resolve()
            if not template.is_relative_to(SKILL_DIR.resolve()) or not template.is_file():
                raise ValueError(f"类型 {key} 的模板必须存在于技能目录内")
        green = config["green_direct_types"]
        if not isinstance(green, list) or any(not isinstance(value, str) or value not in types for value in green):
            raise ValueError("green_direct_types 必须为已支持类型的数组")
        return config
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        sys.exit(f"知识沉淀配置无效 {CONFIG_PATH}: {exc}")


POLICY = load_policy()
TYPE_LABELS = {key: item["label"] for key, item in POLICY["document_types"].items()}
GREEN_DIRECT_TYPES = POLICY["green_direct_types"]
SENSITIVE_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(password|passwd|secret)\s*[:=]\s*\S+"),
)
PENDING_PREFIX = "[待审核] "
CACHE_DIR = Path(os.environ.get("KNOWLEDGE_SEDIMENT_CACHE") or (Path.home() / ".cache" / "knowledge-sediment"))
CACHE_FILE = CACHE_DIR / "knowledge-index.json"
CACHE_TTL = 3600
TITLE_SPLIT = r"[\s,，、;；:：/|()（）\[\]【】]+"


class _Args:
    config = None
    base_url = None
    api_key = None
    timeout = None
    insecure = False
    verbose = False


def client_and_settings():
    settings = wk.load_settings(_Args())
    client = wk.Client(
        settings["base_url"],
        settings["api_key"],
        timeout=settings["timeout"],
        chat_timeout=settings["chat_timeout"],
        verify_ssl=settings["verify_ssl"],
        verbose=False,
    )
    return client, settings


def resolve_kb(client, settings, name):
    kb = name or settings.get("default_kb")
    if not kb:
        sys.exit("缺少知识库：请传 --kb，或在 .weknora.env 设置 WEKNORA_KB_ID")
    return wk.resolve_kb_id(client, kb)


INFO_KEY_MAP = {
    "文档标题": "title",
    "作者": "author",
    "提交人": "submitter",
    "创建时间": "created_at",
    "最后更新时间": "updated_at",
    "文档状态": "status",
}


def parse_info_table(text: str) -> tuple[dict, set[str]]:
    """从一级标题和其下方的文档信息表提取字段，表格是唯一来源。"""
    lines = text.splitlines()
    h1 = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if h1 is None:
        return {}, set()
    meta = {"title": lines[h1][2:].strip()}
    labels = set()
    for line in lines[h1 + 1:]:
        if line.startswith("## "):
            break
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        label, value = cells[0], cells[1]
        if label in INFO_KEY_MAP:
            labels.add(label)
            if value:
                meta[INFO_KEY_MAP[label]] = value
    return meta, labels


def current_git_user() -> str:
    try:
        result = subprocess.run(
            ["git", "config", "user.name"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def validate(meta: dict, labels: set[str], body: str, doc_type: str) -> list[str]:
    errors = []
    if doc_type not in TYPE_LABELS:
        errors.append("未识别文档类型，请使用 --type 指定 config.json 中的类型")
    missing_labels = [label for label in INFO_LABELS if label not in labels]
    if missing_labels:
        errors.append("文档信息表缺少字段: " + ", ".join(missing_labels))
    empty_values = [key for key in REQUIRED_META if not meta.get(key)]
    if empty_values:
        errors.append("文档信息表字段为空: " + ", ".join(empty_values))
    if "submitter" in empty_values:
        user = current_git_user()
        if user:
            errors.append(f"提交人请填写当前 Git 用户: {user}")
    if "待填写" in body:
        errors.append("正文仍包含“待填写”")
    for pattern in SENSITIVE_PATTERNS:
        if pattern.search(body):
            errors.append("正文疑似包含敏感信息: " + pattern.pattern)
    return errors


def with_doc_status(text: str, status: str) -> str:
    """仅修改一级标题下的文档信息表状态，保留正文中的历史说明。"""
    head, separator, tail = text.partition("\n## ")
    head = re.sub(r"(?m)^(\|\s*文档状态\s*\|)[^\r\n]*", lambda match: f"{match[1]} {status} |", head, count=1)
    return head + separator + tail


def short(text: str, limit: int = 300) -> str:
    return re.sub(r"\s+", " ", text or "")[:limit]


def cache_age_text(fetched_at):
    minutes = max(int((time.time() - fetched_at) / 60), 0)
    return f"{minutes} 分钟前" if minutes else "刚刚"


def read_title_cache(kb_id, max_age):
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("kb_id") != kb_id:
        return None
    fetched_at = data.get("fetched_at") or 0
    if max_age is not None and time.time() - fetched_at > max_age:
        return None
    items = data.get("items")
    if not isinstance(items, list):
        return None
    return items, fetched_at


def write_title_cache(kb_id, items):
    payload = {"kb_id": kb_id, "fetched_at": time.time(), "items": items}
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(CACHE_FILE)
    except OSError as exc:
        print(f"（提示）标题缓存写入失败：{exc}")


def fetch_title_index(client, kb_id, max_pages=20):
    items = []
    for page in range(1, max_pages + 1):
        resp = client.get(
            f"/knowledge-bases/{kb_id}/knowledge",
            params={"page": page, "page_size": 100},
        )
        page_items = resp.get("data") or []
        if isinstance(page_items, dict):
            page_items = page_items.get("items") or []
        if not page_items:
            break
        for item in page_items:
            items.append({
                "id": item.get("id") or "",
                "title": item.get("title") or item.get("file_name") or "",
                "folder": item.get("folder_path") or "",
                "status": (item.get("metadata") or {}).get("status") or "",
            })
        if len(page_items) < 100:
            break
    return items


def load_title_index(client, kb_id, refresh=False, max_age=CACHE_TTL):
    if not refresh:
        cached = read_title_cache(kb_id, max_age)
        if cached:
            return cached[0], cached[1], "cache"
    items = fetch_title_index(client, kb_id)
    write_title_cache(kb_id, items)
    return items, time.time(), "remote"


def match_titles(query, items, limit):
    compact = re.sub(r"\s+", "", query)
    tokens = {token.lower() for token in re.split(TITLE_SPLIT, query) if len(token) >= 2}
    tokens.update(compact[index:index + 2] for index in range(len(compact) - 1))
    scored = []
    for item in items:
        low = (item.get("title") or "").lower()
        score = sum(1 for token in tokens if token and token in low)
        if compact and compact in low:
            score += 5
        if score:
            scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1].get("title") or ""))
    return scored[:limit]


def print_title_matches(scored):
    if not scored:
        print("（标题未匹配到条目）")
        return
    for idx, (score, item) in enumerate(scored, 1):
        print(
            f"[{idx}] score={score}  {item.get('title')}  ID={item.get('id')}"
            f"  状态={item.get('status')}  目录={item.get('folder')}"
        )


def run_title_match(client, kb_id, query, limit, refresh=False, max_age=CACHE_TTL):
    items, fetched_at, source = load_title_index(client, kb_id, refresh=refresh, max_age=max_age)
    label = "本地缓存" if source == "cache" else "远端条目列表"
    print(f"【标题匹配】来源：{label}（{cache_age_text(fetched_at)}，共 {len(items)} 条）｜ 仅匹配标题，未做语义检索")
    print_title_matches(match_titles(query, items, limit))


def cmd_search(args):
    client, settings = client_and_settings()
    kb_id = resolve_kb(client, settings, args.kb)
    try:
        resp = client.request(
            "POST",
            f"/knowledge-bases/{kb_id}/hybrid-search",
            body={"query_text": args.query, "match_count": args.top},
            timeout=args.timeout,
        )
    except wk.CliError as exc:
        print(f"【语义检索失败】{exc}")
        if args.no_fallback:
            sys.exit(1)
        print("【降级】改用标题匹配：结果只代表标题包含关键词，不代表语义相关，也未读取正文；"
              "需要语义结果可加 --timeout 180 重试。")
        try:
            run_title_match(client, kb_id, args.query, args.top)
        except wk.CliError as fallback_exc:
            sys.exit(f"标题匹配也失败：{fallback_exc}")
        return
    data = resp.get("data") or []
    if isinstance(data, dict):
        data = data.get("items") or data.get("results") or []
    if not data:
        print("（无匹配结果）")
        return
    for idx, item in enumerate(data, 1):
        title = item.get("knowledge_title") or item.get("title") or "(无标题)"
        print(f"[{idx}] score={item.get('score', '')}  {title} (chunk {item.get('chunk_index', '')})")
        print(short(item.get("content")))
        print()


def cmd_titles(args):
    client, settings = client_and_settings()
    kb_id = resolve_kb(client, settings, args.kb)
    try:
        run_title_match(client, kb_id, args.query, args.limit, refresh=args.refresh, max_age=args.max_age)
    except wk.CliError as exc:
        sys.exit(f"标题匹配失败：{exc}")


def cmd_upload(args):
    path = Path(args.file).expanduser().resolve()
    if not path.is_file():
        sys.exit(f"文件不存在: {path}")

    text = path.read_text(encoding="utf-8")
    meta, labels = parse_info_table(text)
    doc_type = args.doc_type
    errors = validate(meta, labels, text, doc_type)
    if errors:
        print("模板自检未通过：")
        for err in errors:
            print("  - " + err)
        sys.exit(2)

    direct = getattr(args, "direct_publish", False)
    if direct and doc_type not in GREEN_DIRECT_TYPES:
        sys.exit("当前类型未命中绿色直通名单；请先上传待审核，审核后再单独确认发布")
    target_id = getattr(args, "knowledge_id", None)
    ledger_path = Path(str(path) + ".sediment.json")
    if ledger_path.exists() and not target_id:
        sys.exit(f"已有上传台账，停止重复上传；请核对目标后传 --knowledge-id: {ledger_path}")
    state = "publish" if direct else "draft"
    text = with_doc_status(text, "已发布" if direct else "待审核")
    meta, _ = parse_info_table(text)
    title = re.sub(r"^\[待审核\]\s*", "", (meta.get("title") or "").strip())
    if not direct:
        title = PENDING_PREFIX + title

    if args.dry_run:
        print(json.dumps({"dry_run": True, "title": title, "doc_type": doc_type, "folder": args.folder, "status": state}, ensure_ascii=False))
        return

    client, settings = client_and_settings()
    kb_id = resolve_kb(client, settings, args.kb)
    expected_folder = args.folder
    if target_id:
        current = client.get(f"/knowledge/{target_id}").get("data") or {}
        expected = getattr(args, "expected_updated_at", None)
        if not expected or current.get("updated_at") != expected:
            sys.exit("目标版本未确认或已变化，请重新读取正文、展示差异并确认后传 --expected-updated-at")
        if current.get("knowledge_base_id") != kb_id:
            sys.exit("目标知识不属于已确认知识库，停止更新")
        expected_folder = current.get("folder_path") or ""
        resp = client.put(f"/knowledge/manual/{target_id}", {"title": title, "content": text, "status": state})
    else:
        resp = client.post(
            f"/knowledge-bases/{kb_id}/knowledge/manual",
            {"title": title, "content": text, "status": state},
        )
    if isinstance(resp, dict) and resp.get("success") is False:
        sys.exit("保存失败: " + json.dumps(resp, ensure_ascii=False)[:300])
    knowledge = (resp.get("data") or {}) if isinstance(resp, dict) else {}
    knowledge_id = target_id or knowledge.get("id")
    if not knowledge_id:
        sys.exit("保存文档失败: " + json.dumps(resp, ensure_ascii=False)[:300])

    if args.folder and not target_id:
        client.post(
            "/knowledge/folder",
            {"kb_id": kb_id, "knowledge_ids": [knowledge_id], "folder_path": args.folder},
        )

    final = client.get(f"/knowledge/{knowledge_id}").get("data") or {}
    ledger = {
        "knowledge_id": knowledge_id,
        "kb_id": kb_id,
        "kb_name": args.kb or settings.get("default_kb"),
        "doc_type": doc_type,
        "title": final.get("title") or title,
        "author": meta.get("author"),
        "submitter": meta.get("submitter"),
        "doc_status": meta.get("status"),
        "doc_created_at": meta.get("created_at"),
        "doc_updated_at": meta.get("updated_at"),
        "folder": final.get("folder_path") or args.folder,
        "parse_status": final.get("parse_status"),
        "enable_status": final.get("enable_status"),
        "source": str(path),
        "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "operation": "update" if target_id else "create",
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    # 覆盖记录独立保存，保留原上传台账的历史事实。
    if target_id:
        ledger_path = Path(str(path) + ".update.json")
    ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    path.write_text(text, encoding="utf-8")
    print(json.dumps({**ledger, "ledger": str(ledger_path)}, ensure_ascii=False, indent=2))
    if (final.get("metadata") or {}).get("content") != text or final.get("title") != title:
        sys.exit("保存请求已执行，但正文或标题核对失败；保留台账，请人工核对，不自动重试")
    if direct:
        verify_published(client, settings, knowledge_id, title, getattr(args, "verify_query", None), getattr(args, "timeout", 180), expected_folder)
    elif final.get("parse_status") != "draft" or final.get("enable_status") != "disabled" or (expected_folder and final.get("folder_path") != expected_folder):
        sys.exit("保存请求已执行，但待审核状态或正文核对失败；保留台账，请人工核对，不自动重试")


def cmd_publish(args):
    client, settings = client_and_settings()
    knowledge_id = args.knowledge_id
    data = client.get(f"/knowledge/{knowledge_id}").get("data") or {}
    if not data:
        sys.exit(f"未找到知识条目: {knowledge_id}")

    title = (data.get("title") or "").strip()
    if not title.startswith(PENDING_PREFIX.strip()):
        if not args.force:
            sys.exit(f"标题不是待审核文档，拒绝自动发布: {title!r}（确认后加 --force）")
    new_title = re.sub(r"^\[待审核\]\s*", "", title)
    content = ((data.get("metadata") or {}).get("content") or "")
    if not content:
        sys.exit("待审核文档缺少正文内容，无法发布")
    content = with_doc_status(content, "已发布")

    resp = client.put(
        f"/knowledge/manual/{knowledge_id}",
        {"title": new_title, "content": content, "status": "publish"},
    )
    if isinstance(resp, dict) and resp.get("success") is False:
        sys.exit("发布失败: " + json.dumps(resp, ensure_ascii=False)[:300])

    verify_published(client, settings, knowledge_id, new_title, args.verify_query, args.timeout, args.folder or data.get("folder_path"))


def verify_published(client, settings, knowledge_id, title, verify_query, timeout, expected_folder):
    status = ""
    current = {}
    deadline = time.time() + timeout
    while time.time() < deadline:
        current = client.get(f"/knowledge/{knowledge_id}").get("data") or {}
        status = current.get("parse_status") or ""
        if status not in ("pending", "processing", "deleting"):
            break
        time.sleep(3)

    folder = (current.get("folder_path") or "")
    if expected_folder and not folder:
        client.post(
            "/knowledge/folder",
            {"kb_id": current.get("knowledge_base_id"), "knowledge_ids": [knowledge_id], "folder_path": expected_folder},
        )
        current = client.get(f"/knowledge/{knowledge_id}").get("data") or {}
        folder = current.get("folder_path") or ""

    hits = []
    try:
        search = client.post(
            f"/knowledge-bases/{current.get('knowledge_base_id')}/hybrid-search",
            {"query_text": verify_query or title, "match_count": 5},
        )
        items = search.get("data") or []
        if isinstance(items, dict):
            items = items.get("items") or items.get("results") or []
        hits = [
            item.get("knowledge_id")
            for item in items
            if item.get("knowledge_id") == knowledge_id
        ]
    except Exception as exc:  # noqa: BLE001
        hits = []
        print(f"检索验证失败: {exc}")

    result = {
        "knowledge_id": knowledge_id,
        "title": title,
        "folder": folder,
        "parse_status": status,
        "searchable": bool(hits),
        "enable_status": current.get("enable_status"),
        "published_at": datetime.now().isoformat(timespec="seconds"),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not hits or status not in ("completed", "finalizing") or current.get("enable_status") != "enabled" or (expected_folder and folder != expected_folder):
        sys.exit(3)


def cmd_list_drafts(args):
    client, settings = client_and_settings()
    kb_id = resolve_kb(client, settings, args.kb)
    found = 0
    for page in range(1, args.max_pages + 1):
        resp = client.get(
            f"/knowledge-bases/{kb_id}/knowledge",
            params={"page": page, "page_size": 100},
        )
        items = resp.get("data") or []
        if isinstance(items, dict):
            items = items.get("items") or []
        if not items:
            break
        for item in items:
            title = item.get("title") or ""
            if title.startswith(PENDING_PREFIX.strip()):
                found += 1
                print(f"{item.get('id')}  {title}  folder={item.get('folder_path')!r}")
    if not found:
        print("（无待审核文档）")


def cmd_review(args):
    if args.none and args.candidate:
        sys.exit("--none 与 --candidate 只能二选一")
    if args.none:
        print("【沉淀自查】本次会话未检索到值得沉淀的内容。")
        return
    if not args.candidate:
        sys.exit("review 需要 --candidate 文件，或使用 --none 表示无候选")

    path = Path(args.candidate).expanduser().resolve()
    if not path.is_file():
        sys.exit(f"候选文件不存在: {path}")
    text = path.read_text(encoding="utf-8")
    meta, labels = parse_info_table(text)
    doc_type = args.doc_type
    errors = validate(meta, labels, text, doc_type)
    if errors:
        print("【沉淀自查】检测到候选，但模板自检未通过：")
        for err in errors:
            print("  - " + err)
        sys.exit(2)

    title = (meta.get("title") or "").strip()
    green = doc_type in GREEN_DIRECT_TYPES
    print("【沉淀自查】检测到本次对话有值得沉淀知识库的内容")
    print(f"标题：{title}")
    print(f"本地文档地址：{path}")
    print(f"配置地址：{CONFIG_PATH}")
    print("本技能支持类型：" + "、".join(TYPE_LABELS.values()))
    print("绿色直通类型：" + ("、".join(TYPE_LABELS[key] for key in GREEN_DIRECT_TYPES) or "无"))
    print(f"本次类型：{TYPE_LABELS.get(doc_type, doc_type or '未识别')} ｜ 命中绿色直通：{'是，用户确认后可直接发布' if green else '否，先上传待审核'}")
    print(f"知识库：{args.kb or 'weknora-cli 配置的默认库'} ｜ 目录：{args.folder or '未指定'} ｜ 文档状态：{meta.get('status')} ｜ 待审核上传不可检索，确认发布后可检索")
    if args.knowledge_id:
        client, settings = client_and_settings()
        current = client.get(f"/knowledge/{args.knowledge_id}").get("data") or {}
        print(f"目标 ID：{args.knowledge_id} ｜ 状态：{current.get('parse_status')}/{current.get('enable_status')} ｜ updated_at：{current.get('updated_at')}")
        if current.get("enable_status") == "enabled":
            print("选 1 将覆盖已发布条目并退回待审核，将不再可检索；选 3 将覆盖原条目并发布。")
        print("请先核对原文与本地候选差异；写入时须传本次确认的 --expected-updated-at。")
    else:
        print("远端文档：尚未创建；上传或发布成功后回报知识 ID。")
    print("【确认】知识沉淀")
    print("1. " + ("覆盖为待审核（不可检索）" if args.knowledge_id else "上传待审核（不可检索）") + ("" if green else "【推荐】"))
    print("2. 跳过，仅保留本地")
    if green:
        print("3. 确认发布（可检索；已有条目覆盖原 ID）【推荐】")
    else:
        print("当前未命中直通类型，不提供直接发布；后续审核通过可单独确认 publish。")
    valid_choices = ("1", "2", "3") if green else ("1", "2")
    print("请选择 " + "/".join(valid_choices))

    choice = args.choice
    if choice is None and not args.no_input and sys.stdin.isatty():
        while choice not in valid_choices:
            try:
                choice = input("选择：").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n待确认：未收到选择，保留本地候选，不写入知识库。")
                return
            if choice not in valid_choices:
                print("请输入 " + "、".join(valid_choices) + "。")
    if choice is None:
        print("待确认：请通过界面选择，或使用 --choice；保留本地候选，不写入知识库。")
        return
    if choice not in valid_choices:
        sys.exit("当前类型不允许直接发布；未执行写入")
    if choice in ("1", "3"):
        args.file = str(path)
        args.dry_run = False
        args.direct_publish = choice == "3"
        cmd_upload(args)
    elif choice == "2":
        print(f"已跳过：仅保留本地候选 {path}，未写入知识库。")


def build_parser():
    parser = argparse.ArgumentParser(description="Harness 与 WeKnora 知识库最小沉淀闭环")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("search", help="语义检索知识库（失败时降级标题匹配）")
    p.add_argument("query")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--kb")
    p.add_argument("--timeout", type=int, help="本次检索超时秒数，默认取 weknora-cli 配置（60）")
    p.add_argument("--no-fallback", action="store_true", help="语义检索失败时直接退出，不降级标题匹配")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("titles", help="仅按条目标题匹配关键词（本地缓存优先，速度快）")
    p.add_argument("query")
    p.add_argument("--kb")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--refresh", action="store_true", help="忽略缓存，重新拉取条目列表")
    p.add_argument("--max-age", type=int, default=CACHE_TTL, help="缓存有效期秒数，默认 3600")
    p.set_defaults(func=cmd_titles)

    p = sub.add_parser("upload", help="校验并上传待审核文档（平台 draft）")
    p.add_argument("file")
    p.add_argument("--folder", default="案例")
    p.add_argument("--type", dest="doc_type", choices=sorted(TYPE_LABELS), required=True, help="文档类型，必须为 config.json 中已支持的类型")
    p.add_argument("--kb")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--knowledge-id", help="已确认的覆盖目标，保留原 ID")
    p.add_argument("--expected-updated-at", help="确认时读取到的目标版本；覆盖时必填")
    p.set_defaults(func=cmd_upload)

    p = sub.add_parser("publish", help="用户确认审核通过后发布待审核文档")
    p.add_argument("knowledge_id")
    p.add_argument("--folder")
    p.add_argument("--verify-query")
    p.add_argument("--timeout", type=int, default=180)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser("list-drafts", help="列出待审核文档")
    p.add_argument("--kb")
    p.add_argument("--max-pages", type=int, default=5)
    p.set_defaults(func=cmd_list_drafts)

    p = sub.add_parser("review", help="会话沉淀自查")
    p.add_argument("--candidate")
    p.add_argument("--none", action="store_true")
    p.add_argument("--folder", default="案例")
    p.add_argument("--type", dest="doc_type", choices=sorted(TYPE_LABELS))
    p.add_argument("--kb")
    p.add_argument("--choice", choices=("1", "2", "3"), help="仅传用户实际选择：1 上传/覆盖待审核，2 保留本地，3 命中直通类型时确认发布")
    p.add_argument("--knowledge-id", help="已确认的覆盖目标，保留原 ID")
    p.add_argument("--expected-updated-at", help="确认时读取到的目标版本；覆盖时必填")
    p.add_argument("--verify-query")
    p.add_argument("--timeout", type=int, default=180)
    p.add_argument("--no-input", action="store_true", help="仅展示候选，交由界面收集选择；不等待控制台输入")
    p.set_defaults(func=cmd_review)

    return parser


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
