#!/usr/bin/env python3
"""Refresh the portable Harness assets from a project, excluding local credentials."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET

SKILLS = ("development-workflow", "knowledge-sediment", "weknora-cli")
PROJECT_FILES = (
    "AGENTS.md",
    "docs/ai/architecture/code-map.md",
    "docs/ai/architecture/boundaries.md",
    "docs/ai/conventions/java-conventions.md",
    "docs/ai/conventions/database-conventions.md",
    "docs/ai/test/test-conventions.md",
    "docs/ai/review/review.md",
)
ENV_EXAMPLE = (
    "# WeKnora 连接配置，环境或服务地址变更时，修改此文件即可\n"
    "\n"
    "# BASE_URL\n"
    "WEKNORA_BASE_URL=××××\n"
    "\n"
    "# API_KEY\n"
    "WEKNORA_API_KEY=××××\n"
    "\n"
    "# 默认知识库（名称或 UUID）\n"
    "WEKNORA_KB_ID=××××\n"
).encode("utf-8")


def within(base: Path, path: Path) -> Path:
    if not path.resolve().is_relative_to(base.resolve()):
        raise ValueError(f"Path escapes intended directory: {path}")
    if path.is_symlink():
        raise ValueError(f"Symbolic-link resources are not packaged: {path}")
    return path


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".refresh-" + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def resource_files(root: Path) -> list[Path]:
    """Enumerate files without including runtime state or following escaped links."""
    if not root.exists():
        return []
    files = []
    for path in root.rglob("*"):
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        within(root, path)
        if path.is_file():
            files.append(path)
    return sorted(files)


def skill_assets(project: Path) -> dict[str, bytes]:
    """Use explicit entry points and known resource directories, not a user's whole skill tree."""
    desired: dict[str, bytes] = {}
    roots = {
        "development-workflow": ("SKILL.md",),
        "knowledge-sediment": ("SKILL.md", "sediment.py", "config.json"),
        "weknora-cli": ("SKILL.md", "weknora.py"),
    }
    directories = {
        "development-workflow": ("templates",),
        "knowledge-sediment": ("templates",),
        "weknora-cli": ("docs", "templates"),
    }
    for name in SKILLS:
        source_root = within(project, project / ".agents/skills" / name)
        for relative in roots[name]:
            source = within(source_root, source_root / relative)
            if not source.is_file():
                raise ValueError(f"Required skill resource is missing: {name}/{relative}")
            desired[f"assets/skills/{name}/{relative}"] = source.read_bytes()
        for directory in directories[name]:
            resource_root = within(source_root, source_root / directory)
            for source in resource_files(resource_root):
                relative = source.relative_to(source_root).as_posix()
                if source.name in ("weknora.env.example", ".weknora.env.example"):
                    desired[f"assets/skills/{name}/{relative}"] = ENV_EXAMPLE
                elif source.suffix in (".md", ".json"):
                    desired[f"assets/skills/{name}/{relative}"] = source.read_bytes()
        if name == "weknora-cli":
            desired[f"assets/skills/{name}/.weknora.env.example"] = ENV_EXAMPLE
    return desired


def project_identity(project: Path) -> dict[str, str | None]:
    identity: dict[str, str | None] = {"repo_name": project.name, "maven_artifact_id": None}
    pom = within(project, project / "pom.xml")
    if pom.is_file():
        try:
            root = ET.fromstring(pom.read_bytes())
            artifact = next((item for item in root if item.tag.rsplit("}", 1)[-1] == "artifactId"), None)
            if artifact is not None and artifact.text:
                identity["maven_artifact_id"] = artifact.text.strip()
        except (ET.ParseError, OSError):
            pass
    if (project / ".git").exists():
        try:
            run = subprocess.run(["git", "-C", str(project), "config", "--get", "remote.origin.url"],
                                 capture_output=True, text=True, timeout=10)
            if run.returncode == 0:
                # Keep only a conservative repository basename, never an URL, host, username or token.
                name = run.stdout.strip().replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
                name = name.removesuffix(".git")
                if re.fullmatch(r"[A-Za-z0-9_.-]+", name):
                    identity["remote_repo_name"] = name
        except (OSError, subprocess.TimeoutExpired):
            pass
    return identity


def validate_asset_path(relative: str) -> None:
    name = Path(relative).name
    if (name.startswith(".env") or
            (name.startswith(".weknora.env") and name != ".weknora.env.example") or
            name in (".npmrc", ".netrc") or
            name.endswith((".sediment.json", ".update.json"))):
        raise ValueError(f"Private runtime state must not be bundled: {relative}")
    if relative.startswith("assets/skills/harness-init/"):
        raise ValueError("Do not recursively bundle harness-init inside its own assets")


def build_manifest(bundle: Path, project: Path) -> dict:
    files = {}
    for path in resource_files(within(bundle, bundle / "assets")):
        relative = path.relative_to(bundle).as_posix()
        validate_asset_path(relative)
        files[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    bootstrap_paths = [within(bundle, bundle / "SKILL.md")]
    for directory, suffix in (("scripts", ".py"), ("references", ".md"), ("tests", ".py")):
        bootstrap_paths.extend(path for path in resource_files(within(bundle, bundle / directory)) if path.suffix == suffix)
    bootstrap = {}
    for path in sorted(bootstrap_paths):
        if not path.is_file():
            raise ValueError(f"Missing bootstrap entry: {path}")
        bootstrap[path.relative_to(bundle).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"version": "1.0", "schema_version": 4, "skills": list(SKILLS),
            "project_identity": project_identity(project), "files": files, "bootstrap_files": bootstrap}


def generic_common_entry(source: bytes, generic: bytes) -> bytes:
    """Keep target-specific preamble, then use the project's common rules verbatim."""
    anchor = "## 质量与操作边界".encode("utf-8")
    if source.count(anchor) != 1 or generic.count(anchor) != 1:
        raise ValueError("Common AGENTS.md section anchor is missing or duplicated")
    for name, entry in (("source", source), ("generic", generic)):
        headings = re.findall(rb"(?m)^## ([^\r\n]+)", entry)
        if headings.count("项目概览".encode("utf-8")) != 1 or "项目事实".encode("utf-8") in headings:
            raise ValueError(f"{name} AGENTS.md must retain the fixed 项目概览 heading")
    prefix = generic[:generic.index(anchor)]
    first_section = prefix.find(b"## ")
    if first_section >= 0 and b"\n" in source and b"\n" in prefix:
        title = prefix.partition(b"\n")[0]
        source_intro = source.partition(b"\n")[2].split(b"## ", 1)[0]
        prefix = title + b"\n" + source_intro + prefix[first_section:]
    return prefix + source[source.index(anchor):]


def generic_review_rules(source: bytes) -> bytes:
    """Return reference review rules verbatim without injected explanatory text."""
    title, separator, body = source.partition(b"\n")
    if not separator:
        raise ValueError("Review rules must include a title and body")
    return source


def refresh(project: Path, bundle: Path, *, capture_project: bool = False,
            dry_run: bool = False, write_manifest: bool = True,
            backup_directory: Path | None = None) -> dict:
    project, bundle = project.expanduser().resolve(), bundle.expanduser().resolve()
    if not project.is_dir() or not bundle.is_dir():
        raise ValueError("Project and bundle roots must be existing directories")
    desired = skill_assets(project)
    controlled = [bundle / "assets/skills"]
    if capture_project:
        controlled.append(bundle / "assets/project-docs")
        for relative in PROJECT_FILES:
            source = within(project, project / relative)
            if not source.is_file():
                raise ValueError(f"Required project snapshot document is missing: {relative}")
            desired[f"assets/project-docs/{relative}"] = source.read_bytes()
        generic_root = within(bundle, bundle / "assets/generic-project-docs")
        generic_entry = within(bundle, generic_root / "AGENTS.md")
        if generic_entry.is_file():
            desired["assets/generic-project-docs/AGENTS.md"] = generic_common_entry(
                desired["assets/project-docs/AGENTS.md"], generic_entry.read_bytes())
            desired["assets/generic-project-docs/docs/ai/test/test-conventions.md"] = desired[
                "assets/project-docs/docs/ai/test/test-conventions.md"]
            desired["assets/generic-project-docs/docs/ai/review/review.md"] = generic_review_rules(
                desired["assets/project-docs/docs/ai/review/review.md"])
    if capture_project:
        # Validate against the shipped contract, not headings read from the new source itself.
        spec = importlib.util.spec_from_file_location("harness_refresh_validator", Path(__file__).with_name("validate_documents.py"))
        validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validator)
        validation = validator.validate(project, "snapshot", verify_verbatim=False)
        if validation["errors"]:
            raise ValueError("Captured project violates document skeleton: " + json.dumps(validation["errors"], ensure_ascii=True))
    if capture_project:
        # Check both generated baselines, including the preserved generic prefix, before writing either.
        with tempfile.TemporaryDirectory(prefix="harness-refresh-docs-") as temporary:
            stage = Path(temporary)
            for kind, baseline in (("project-docs", "snapshot"), ("generic-project-docs", "generic")):
                source_root = bundle / "assets" / kind
                prefix = f"assets/{kind}/"
                updates = {path.removeprefix(prefix): data for path, data in desired.items() if path.startswith(prefix)}
                if not source_root.exists() and not updates:
                    continue
                staged = stage / kind
                staged.mkdir()
                if source_root.exists():
                    for source in resource_files(source_root):
                        target = staged / source.relative_to(source_root)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(source.read_bytes())
                for relative, data in updates.items():
                    target = staged / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                validation = validator.validate(staged, baseline, allow_template_slots=True, verify_verbatim=False)
                if validation["errors"]:
                    raise ValueError(f"Generated {baseline} violates document skeleton: " + json.dumps(validation["errors"], ensure_ascii=True))
    plans = []
    for relative, data in sorted(desired.items()):
        target = within(bundle, bundle / relative)
        if target.exists() and not target.is_file():
            raise ValueError(f"Resource destination is not a file: {target}")
        old = target.read_bytes() if target.is_file() else None
        action = "identical" if old == data else "create" if old is None else "update"
        plans.append({"path": relative, "action": action, "data": data})
    obsolete = []
    for directory in controlled:
        within(bundle, directory)
        for path in resource_files(directory):
            relative = path.relative_to(bundle).as_posix()
            if relative not in desired:
                obsolete.append(relative)
    for relative in desired:
        validate_asset_path(relative)
    for path in resource_files(within(bundle, bundle / "assets")):
        relative = path.relative_to(bundle).as_posix()
        if relative not in obsolete:
            validate_asset_path(relative)
    result = {"status": "planned" if dry_run else "refreshed", "project": str(project),
              "bundle": str(bundle), "skills": list(SKILLS), "captured_project": capture_project,
              "manifest_generated": not dry_run and write_manifest,
              "files": [{key: value for key, value in row.items() if key != "data"} for row in plans],
              "obsolete": sorted(obsolete), "credential_policy": "Real .weknora.env and runtime state are excluded; examples are blank."}
    if dry_run:
        return result
    backup_base = backup_directory or (project / "docs/ai/.work" /
                                      (datetime.now().strftime("%Y%m%d") + "-harness-bundle-refresh") / "artifacts/backups")
    backup = within(project, backup_base /
                    ("refresh-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]))
    for relative in obsolete:
        source = within(bundle, bundle / relative)
        target = within(project, backup / relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        result.setdefault("archived", []).append(str(target.relative_to(project)))
    for row in plans:
        if row["action"] == "identical":
            continue
        target = within(bundle, bundle / row["path"])
        if row["action"] == "update":
            archive = within(project, backup / row["path"])
            archive.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, archive)
            result.setdefault("archived", []).append(str(archive.relative_to(project)))
        atomic_write(target, row["data"])
    if write_manifest:
        manifest = build_manifest(bundle, project)
        previous_manifest = bundle / "bundle-manifest.json"
        if not capture_project and previous_manifest.is_file():
            # An asset-only refresh must not relabel an unchanged snapshot as another project.
            manifest["project_identity"] = json.loads(previous_manifest.read_text(encoding="utf-8-sig")).get("project_identity", {})
        target = within(bundle, bundle / "bundle-manifest.json")
        data = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        previous = target.read_bytes() if target.is_file() else None
        if previous != data:
            if previous is not None:
                archive = within(project, backup / "bundle-manifest.json")
                archive.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, archive)
                result.setdefault("archived", []).append(str(archive.relative_to(project)))
            atomic_write(target, data)
        result["asset_count"] = len(manifest["files"])
        result["bootstrap_count"] = len(manifest["bootstrap_files"])
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--capture-project", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        result = refresh(Path(args.project_root), Path(__file__).resolve().parent.parent,
                         capture_project=args.capture_project, dry_run=args.dry_run)
        code = 0
    except (OSError, ValueError, TypeError) as error:
        result, code = {"status": "error", "error": str(error)}, 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
