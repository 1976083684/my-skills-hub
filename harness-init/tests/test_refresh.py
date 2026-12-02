"""Portable bundle refresh invariants using only temporary projects."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/refresh_bundle.py"
SPEC = importlib.util.spec_from_file_location("refresh_bundle_under_test", SCRIPT)
refresh = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(refresh)


def put(root, relative, data):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="harness-refresh-test-")
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.project, self.bundle = base / "project", base / "bundle"
        self.project.mkdir()
        self.bundle.mkdir()
        for name in refresh.SKILLS:
            put(self.project, f".agents/skills/{name}/SKILL.md", "entry " + name)
        put(self.project, ".agents/skills/development-workflow/templates/report.md", "report fixture")
        put(self.project, ".agents/skills/knowledge-sediment/sediment.py", "# fixture")
        put(self.project, ".agents/skills/knowledge-sediment/config.json", '{"document_types": {}}')
        put(self.project, ".agents/skills/knowledge-sediment/templates/case.md", "case fixture")
        put(self.project, ".agents/skills/weknora-cli/weknora.py", "# fixture")
        put(self.project, ".agents/skills/weknora-cli/install.sh", "# fixture")
        put(self.project, ".agents/skills/weknora-cli/docs/API-MAPPING.md", "mapping fixture")
        put(self.project, ".agents/skills/weknora-cli/templates/mcp.json", '{"mcpServers":{}}')
        put(self.project, ".agents/skills/weknora-cli/.weknora.env", "WEKNORA_API_KEY=secret-never-package")
        put(self.project, ".agents/skills/weknora-cli/templates/weknora.env.example", "WEKNORA_API_KEY=secret-never-package")
        put(self.project, ".agents/skills/weknora-cli/__pycache__/cache.pyc", b"cache")
        put(self.project, ".agents/skills/knowledge-sediment/private.sediment.json", '{"secret":"never-package"}')
        for relative in refresh.PROJECT_FILES:
            put(self.project, relative, (SCRIPT.parents[1] / "assets/project-docs" / relative).read_bytes())
        put(self.project, "pom.xml", '<project><parent><artifactId>parent-only</artifactId></parent><artifactId>root-project</artifactId></project>')
        put(self.bundle, "SKILL.md", "harness bootstrap")
        put(self.bundle, "scripts/tool.py", "# fixture")
        put(self.bundle, "references/rules.md", "rules fixture")
        put(self.bundle, "tests/test_fixture.py", "# fixture")
        put(self.bundle, "scripts/__pycache__/cache.pyc", b"cache")
        put(self.bundle, "assets/browser-mcp/package.json", '{"private":true}')
        put(self.bundle, "assets/skills/create-test-doc/SKILL.md", "legacy skill")
        put(self.bundle, "assets/project-docs/docs/ai/workflows/development.md", "legacy workflow")

    def test_credentials_and_runtime_state_are_not_packaged(self):
        assets = refresh.skill_assets(self.project)
        self.assertFalse(any(path.endswith(".weknora.env") or "__pycache__" in path or "sediment.json" in path for path in assets))
        self.assertFalse(any(b"secret-never-package" in data for data in assets.values()))
        self.assertEqual(assets["assets/skills/weknora-cli/.weknora.env.example"], refresh.ENV_EXAMPLE)
        self.assertEqual(assets["assets/skills/weknora-cli/templates/weknora.env.example"], refresh.ENV_EXAMPLE)
        self.assertIn("assets/skills/development-workflow/templates/report.md", assets)

    def test_snapshot_captures_exact_current_documents_and_archives_stale_assets(self):
        result = refresh.refresh(self.project, self.bundle, capture_project=True)
        self.assertTrue(result["manifest_generated"])
        self.assertFalse((self.bundle / "assets/skills/create-test-doc/SKILL.md").exists())
        self.assertFalse((self.bundle / "assets/project-docs/docs/ai/workflows/development.md").exists())
        self.assertTrue(result["archived"])
        for relative in refresh.PROJECT_FILES:
            self.assertEqual((self.project / relative).read_bytes(),
                             (self.bundle / "assets/project-docs" / relative).read_bytes())
        manifest = json.loads((self.bundle / "bundle-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["skills"], list(refresh.SKILLS))
        self.assertEqual(manifest["project_identity"]["maven_artifact_id"], "root-project")
        for relative, digest in {**manifest["files"], **manifest["bootstrap_files"]}.items():
            self.assertEqual(hashlib.sha256((self.bundle / relative).read_bytes()).hexdigest(), digest)
        self.assertIn("tests/test_fixture.py", manifest["bootstrap_files"])
        self.assertFalse(any("__pycache__" in path for path in manifest["bootstrap_files"]))

    def test_dry_run_does_not_modify_project_or_bundle(self):
        before_project, before_bundle = snapshot(self.project), snapshot(self.bundle)
        result = refresh.refresh(self.project, self.bundle, capture_project=True, dry_run=True)
        self.assertEqual(result["status"], "planned")
        self.assertEqual(snapshot(self.project), before_project)
        self.assertEqual(snapshot(self.bundle), before_bundle)

    def test_repeated_refresh_is_idempotent(self):
        refresh.refresh(self.project, self.bundle, capture_project=True)
        before = snapshot(self.bundle)
        result = refresh.refresh(self.project, self.bundle, capture_project=True)
        self.assertEqual(snapshot(self.bundle), before)
        self.assertFalse(result["obsolete"])
        self.assertFalse(result.get("archived"))
        self.assertTrue(all(item["action"] == "identical" for item in result["files"]))

    def test_missing_source_is_detected_before_writes(self):
        (self.project / "docs/ai/review/review.md").unlink()
        before = snapshot(self.bundle)
        with self.assertRaisesRegex(ValueError, "snapshot document is missing"):
            refresh.refresh(self.project, self.bundle, capture_project=True)
        self.assertEqual(snapshot(self.bundle), before)

    def test_escaping_paths_and_recursive_self_bundle_are_rejected(self):
        with self.assertRaises(ValueError):
            refresh.within(self.bundle, self.project / "outside.txt")
        with self.assertRaises(ValueError):
            refresh.validate_asset_path("assets/skills/harness-init/SKILL.md")
        for relative in ("assets/browser-mcp/.npmrc", "assets/browser-mcp/.env", "assets/skills/knowledge-sediment/item.update.json"):
            with self.assertRaises(ValueError):
                refresh.validate_asset_path(relative)

    def test_unmanaged_private_asset_blocks_refresh_before_writes(self):
        put(self.bundle, "assets/browser-mcp/.env", "token=fixture")
        before = snapshot(self.bundle)
        with self.assertRaisesRegex(ValueError, "Private runtime state"):
            refresh.refresh(self.project, self.bundle, capture_project=True)
        self.assertEqual(snapshot(self.bundle), before)

    def test_asset_only_staging_does_not_touch_snapshot_or_manifest(self):
        before_doc = (self.bundle / "assets/project-docs/docs/ai/workflows/development.md").read_bytes()
        result = refresh.refresh(self.project, self.bundle, write_manifest=False)
        self.assertFalse(result["manifest_generated"])
        self.assertFalse((self.bundle / "bundle-manifest.json").exists())
        self.assertEqual((self.bundle / "assets/project-docs/docs/ai/workflows/development.md").read_bytes(), before_doc)

    def test_generic_common_rules_follow_source_without_copying_project_facts(self):
        common = "## 质量与操作边界\n\n原文质量要求。\n\n## 会话启动技能检查\n\n原文启动要求。\n"
        source = "# 来源项目\n\n通用首段。\n\n## 项目概览\n\n来源业务事实。\n\n" + common
        generic = "# {{PROJECT_NAME}}\n\n旧首段。\n\n## 项目概览\n\n目标事实待扫描。\n\n## 质量与操作边界\n\n旧规则与多余章节。\n"
        put(self.project, "AGENTS.md", source)
        put(self.project, "docs/ai/review/review.md", "# 审查规则\n\n原始审查正文。\n")
        path = put(self.bundle, "assets/generic-project-docs/AGENTS.md", generic)
        actual = refresh.generic_common_entry(source.encode("utf-8"), generic.encode("utf-8")).decode("utf-8")
        path.write_text(actual, encoding="utf-8")
        self.assertEqual(actual[actual.index("## 质量与操作边界"):], common)
        self.assertIn("# {{PROJECT_NAME}}\n\n通用首段。", actual)
        self.assertIn("目标事实待扫描。", actual)
        self.assertNotIn("来源业务事实", actual)
        self.assertNotIn("旧首段", actual)
        self.assertNotIn("旧规则", actual)
        self.assertIn("## 项目概览", actual)
        self.assertNotIn("## 项目事实", actual)

    def test_refresh_rejects_entry_title_drift_before_writes(self):
        path = self.project / "AGENTS.md"
        path.write_text(path.read_text(encoding="utf-8").replace("## 项目概览", "## 项目事实"), encoding="utf-8")
        before = snapshot(self.bundle)
        with self.assertRaisesRegex(ValueError, "violates document skeleton"):
            refresh.refresh(self.project, self.bundle, capture_project=True)
        self.assertEqual(snapshot(self.bundle), before)

    def test_asset_only_refresh_preserves_snapshot_identity(self):
        refresh.refresh(self.project, self.bundle, capture_project=True)
        path = self.bundle / "bundle-manifest.json"
        identity = json.loads(path.read_text(encoding="utf-8"))["project_identity"]
        (self.project / "pom.xml").write_text("<project><artifactId>other</artifactId></project>", encoding="utf-8")
        refresh.refresh(self.project, self.bundle)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["project_identity"], identity)

    def test_common_entry_rejects_generic_wrong_title(self):
        source = (SCRIPT.parents[1] / "assets/project-docs/AGENTS.md").read_bytes()
        generic = (SCRIPT.parents[1] / "assets/generic-project-docs/AGENTS.md").read_bytes()
        with self.assertRaisesRegex(ValueError, "fixed"):
            refresh.generic_common_entry(source, generic.replace("## 项目概览".encode(), "## 项目事实".encode()))

    def test_refresh_rejects_wrong_preserved_generic_prefix_before_writes(self):
        import shutil
        source = SCRIPT.parents[1] / "assets/generic-project-docs"
        target = self.bundle / "assets/generic-project-docs"
        shutil.copytree(source, target)
        path = target / "AGENTS.md"
        path.write_text(path.read_text(encoding="utf-8").replace("## 快速导航", "## 导航"), encoding="utf-8")
        before = snapshot(self.bundle)
        with self.assertRaisesRegex(ValueError, "Generated generic"):
            refresh.refresh(self.project, self.bundle, capture_project=True)
        self.assertEqual(snapshot(self.bundle), before)

    def test_invalid_common_anchor_does_not_modify_bundle(self):
        put(self.bundle, "assets/generic-project-docs/AGENTS.md", "# generic\n\n## 项目概览\n\nold\n")
        before = snapshot(self.bundle)
        with self.assertRaisesRegex(ValueError, "section anchor"):
            refresh.refresh(self.project, self.bundle, capture_project=True)
        self.assertEqual(snapshot(self.bundle), before)

    def test_review_keeps_original_rules_byte_exact(self):
        source = "# 审查规则\n\n## 判定口径\n\n保持原文。\n## Spring 检查\n\n仅对应技术适用。\n".encode("utf-8")
        actual = refresh.generic_review_rules(source)
        self.assertTrue(actual.startswith("# 审查规则\n".encode("utf-8")))
        self.assertTrue(actual.endswith(source.partition(b"\n")[2]))
        self.assertEqual(actual, source)


if __name__ == "__main__":
    unittest.main()
