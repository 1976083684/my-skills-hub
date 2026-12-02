#!/usr/bin/env python3
"""Read-only validation of the Harness document structure; content needs semantic review."""
import argparse
import json
from pathlib import Path
import re

BUNDLE = Path(__file__).resolve().parents[1]
ENTRY_HEADINGS = ["## 快速导航", "## 项目概览", "## 质量与操作边界", "## 代码修改后的必做自审",
                  "## 任务结束知识沉淀（必做）", "## 技能使用", "### 可选研发流程入口", "## 会话启动技能检查"]
SKILLS = {"development-workflow", "knowledge-sediment", "weknora-cli"}


def sections(text):
    """Read ATX headings outside fenced code; retain bodies for empty-section checks."""
    result = []
    fence = None
    for line in text.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            value = marker.group(1)
            if fence is None:
                fence = value
            elif value[0] == fence[0] and len(value) >= len(fence) and not line[marker.end():].strip():
                fence = None
            if result:
                result[-1][1].append(line)
            continue
        heading = re.match(r"^ {0,3}(#{1,6}) +(.+?) *#* *$", line) if fence is None else None
        if heading:
            result.append([heading.group(1) + " " + heading.group(2), []])
        elif result:
            result[-1][1].append(line)
    return result


def selected_profile(project, requested="auto"):
    profiles = json.loads((BUNDLE / "assets/convention-profiles.json").read_text(encoding="utf-8"))["profiles"]
    if requested != "auto":
        if requested != "generic" and requested not in profiles:
            raise ValueError("Unknown convention profile: " + requested)
        return requested
    for name, profile in profiles.items():
        patterns = profile.get("content_patterns", {})
        if any((project / path).is_file() and (path not in patterns or re.search(patterns[path], (project / path).read_text(encoding="utf-8-sig"))) for path in profile["build_files"]) or any(
                next(project.glob(pattern), None) is not None for pattern in profile["source_globs"]):
            return name
    return "generic"


def profile_conventions(name):
    if name == "generic":
        return {}
    return json.loads((BUNDLE / "assets/convention-profiles.json").read_text(encoding="utf-8"))["profiles"][name]["conventions"]


def validate(project, baseline="generic", skills=None, allow_template_slots=False, profile="auto", client="project", verify_verbatim=True):
    chosen = SKILLS if skills is None else set(skills)
    if not chosen.issubset(SKILLS):
        raise ValueError("Unknown selected skills")
    template_root = BUNDLE / "assets" / ("generic-project-docs" if baseline == "generic" else "project-docs")
    convention_profile = "java" if baseline == "snapshot" else selected_profile(project, profile)
    exact_conventions = profile_conventions(convention_profile)
    errors = []
    for template in [template_root / "AGENTS.md", *sorted((template_root / "docs/ai").rglob("*.md"))]:
        relative = template.relative_to(template_root)
        if exact_conventions and relative.name == "language-conventions.md":
            language_target = next(name for name in exact_conventions if name != "docs/ai/conventions/database-conventions.md")
            relative = Path(language_target)
        target = project / relative
        if relative.name in ("language-conventions.md", "java-conventions.md") and not target.is_file():
            alternatives = [p for p in (project / "docs/ai/conventions").glob("*-conventions.md")
                            if p.name != "database-conventions.md"]
            if len(alternatives) == 1:
                target = alternatives[0]
        label = target.relative_to(project).as_posix()
        if not target.is_file():
            errors.append({"file": label, "error": "missing document"})
            continue
        text = target.read_text(encoding="utf-8-sig")
        if verify_verbatim and relative.as_posix() in exact_conventions:
            original = (BUNDLE / exact_conventions[relative.as_posix()]).read_bytes()
            if target.read_bytes() != original:
                errors.append({"file": label, "error": "convention content differs from verbatim profile", "profile": convention_profile})
        if convention_profile == "java" and (project / "docs/ai/conventions/language-conventions.md").exists() and relative.name == "java-conventions.md":
            errors.append({"file": "docs/ai/conventions/language-conventions.md", "error": "legacy generic convention retained; Java profile requires manual reconciliation"})
        if verify_verbatim and relative.as_posix() in ('docs/ai/test/test-conventions.md', 'docs/ai/review/review.md'):
            original = (BUNDLE / 'assets/project-docs' / relative).read_bytes()
            if client == 'claude':
                original = original.replace(b'.agents/skills', b'.claude/skills')
            if target.read_bytes() != original:
                errors.append({"file": label, "error": "common rule document differs from verbatim template"})
        reference = template
        if relative.as_posix() in exact_conventions:
            reference = BUNDLE / exact_conventions[relative.as_posix()]
        elif baseline == "generic" and relative.name != "AGENTS.md":
            reference_relative = relative
            if relative.name == "language-conventions.md":
                reference_relative = relative.with_name("java-conventions.md")
            reference = BUNDLE / "assets/project-docs" / reference_relative
        expected = [row[0] for row in sections(reference.read_text(encoding="utf-8-sig"))]
        actual_sections = sections(text)
        actual = [row[0] for row in actual_sections]
        if relative.name == "AGENTS.md":
            expected = list(ENTRY_HEADINGS)
            if "knowledge-sediment" not in chosen:
                expected.remove("## 任务结束知识沉淀（必做）")
            valid = bool(actual) and bool(re.fullmatch(r"# .+ 主索引", actual[0])) and actual[1:] == expected
            canonical = (BUNDLE / "assets/project-docs/AGENTS.md").read_text(encoding="utf-8-sig")
            if client == "claude":
                canonical = canonical.replace(".agents/skills", ".claude/skills")
            common_started = False
            actual_bodies = {h: "\n".join(body).strip() for h, body in actual_sections}
            for h, body in sections(canonical):
                common_started = common_started or h == "## 质量与操作边界"
                if not common_started:
                    continue
                if "knowledge-sediment" not in chosen and h in ("## 任务结束知识沉淀（必做）", "## 会话启动技能检查"):
                    continue
                if verify_verbatim and actual_bodies.get(h) != "\n".join(body).strip():
                    errors.append({"file": label, "error": "common section differs from verbatim template", "heading": h})
            overview = next((body for heading, body in actual_sections if heading == "## 项目概览"), [])
            table_lines = {re.sub(r"\s+", "", line) for line in overview if line.lstrip().startswith("|")}
            if not {"|技术|说明|", "|模块|打包|说明|"}.issubset(table_lines):
                errors.append({"file": label, "error": "overview technology/module table skeleton missing"})
            for link in re.findall(r"\]\((docs/ai/[^)#]+)(?:#[^)]*)?\)", text):
                if not (project / link).is_file():
                    errors.append({"file": label, "error": "broken document navigation", "target": link})
        elif relative.name == "code-map.md":
            # Module names/roles and count are target facts; the two fixed headings are invariant.
            modules = [h for h in actual if h.startswith("## ") and h != "## 资源与 SQL"]
            valid = (bool(actual) and actual[0] == "# 代码地图"
                     and actual.count("# 代码地图") == 1 and actual.count("## 资源与 SQL") == 1
                     and bool(modules) and len(actual) == len(modules) + 2
                     and len(set(modules)) == len(modules)
                     and all(re.fullmatch(r"## .+（.+）", h) for h in modules))
        else:
            if relative.name in ("language-conventions.md", "java-conventions.md"):
                actual = [re.sub(r"^# 编码规范（[^（）]+）$", "# 编码规范", h) for h in actual]
                expected = [re.sub(r"^# 编码规范（[^（）]+）$", "# 编码规范", h) for h in expected]
            valid = actual == expected
        if not valid:
            errors.append({"file": label, "error": "heading text, level, order or module structure differs",
                           "expected": expected, "actual": actual})
        if not allow_template_slots and re.search(r"\{\{[^{}]+\}\}", text):
            errors.append({"file": label, "error": "unfilled template slot"})
        for index, (heading, body) in enumerate(actual_sections):
            has_child = index + 1 < len(actual_sections) and len(actual_sections[index + 1][0].split(" ", 1)[0]) > len(heading.split(" ", 1)[0])
            if not has_child and not any(line.strip() and not line.strip().startswith("<!--") for line in body):
                errors.append({"file": label, "error": "empty section", "heading": heading})
    return {"status": "failed" if errors else "passed", "scope": "structure_and_verbatim_templates_project_facts_require_review", "profile": convention_profile, "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--baseline", choices=("generic", "snapshot"), default="generic")
    parser.add_argument("--skills", default="all", help="all or the comma-separated skills selected for installation")
    parser.add_argument("--profile", default="auto", help="auto, generic, or a registered convention profile")
    parser.add_argument("--client", choices=("project", "codex", "claude", "both"), default="project")
    args = parser.parse_args()
    if not args.project_root.is_dir():
        parser.error("project-root must be an existing directory")
    chosen = SKILLS if args.skills == "all" else set(args.skills.split(","))
    if not chosen.issubset(SKILLS):
        parser.error("unknown selected skills")
    result = validate(args.project_root.resolve(), args.baseline, chosen, profile=args.profile, client=args.client)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
