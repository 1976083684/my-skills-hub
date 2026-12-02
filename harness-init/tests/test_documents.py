"""Exercise structure drift and allowed target facts in isolated document trees."""
import importlib.util
from pathlib import Path
import shutil
import re
import tempfile
import unittest

BUNDLE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("document_validator", BUNDLE / "scripts/validate_documents.py")
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)


class DocumentStructureTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="harness-doc-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        shutil.copytree(BUNDLE / "assets/generic-project-docs/docs", self.root / "docs")
        entry = re.sub(r"\{\{[^{}]+\}\}", "orders", (BUNDLE / "assets/generic-project-docs/AGENTS.md").read_text(encoding="utf-8"))
        (self.root / "AGENTS.md").write_text(entry, encoding="utf-8")
        self.map = self.root / "docs/ai/architecture/code-map.md"
        self.map.write_text(self.map.read_text(encoding="utf-8").replace("{{MODULE_NAME}}", "orders").replace("{{MODULE_ROLE}}", "订单模块"), encoding="utf-8")

    def test_actual_module_and_language_names_are_allowed(self):
        path = self.root / "docs/ai/conventions/language-conventions.md"
        text = path.read_text(encoding="utf-8").replace("# 编码规范", "# 编码规范（Java）", 1)
        path.rename(path.with_name("java-conventions.md"))
        path.with_name("java-conventions.md").write_text(text, encoding="utf-8")
        entry = self.root / "AGENTS.md"
        entry.write_text(entry.read_text(encoding="utf-8").replace("language-conventions.md", "java-conventions.md"), encoding="utf-8")
        self.assertEqual(validator.validate(self.root)["status"], "passed")

    def test_entry_title_drift_missing_section_and_navigation_are_rejected(self):
        path = self.root / "AGENTS.md"
        original = path.read_text(encoding="utf-8")
        variants = [original.replace("## 项目概览", "## 项目事实"),
                    original.replace("## 项目概览", "### 项目概览"),
                    original.replace("## 代码修改后的必做自审", "正文自审"),
                    original.replace("docs/ai/architecture/code-map.md", "docs/ai/missing.md")]
        for changed in variants:
            with self.subTest(changed=changed[:30]):
                path.write_text(changed, encoding="utf-8")
                self.assertEqual(validator.validate(self.root)["status"], "failed")

    def test_explicit_skill_selection_controls_optional_entry(self):
        path = self.root / "AGENTS.md"
        text = path.read_text(encoding="utf-8")
        start = text.index("## 任务结束知识沉淀（必做）")
        end = text.index("## 技能使用", start)
        path.write_text(text[:start] + text[end:], encoding="utf-8")
        self.assertEqual(validator.validate(self.root)["status"], "failed")
        self.assertEqual(validator.validate(self.root, skills=["development-workflow"])["status"], "passed")

    def test_each_fixed_entry_heading_is_checked(self):
        path = self.root / "AGENTS.md"
        original = path.read_text(encoding="utf-8")
        for heading in validator.ENTRY_HEADINGS:
            with self.subTest(heading=heading):
                path.write_text(original.replace(heading, heading + "已改名", 1), encoding="utf-8")
                self.assertEqual(validator.validate(self.root)["status"], "failed")

    def test_each_document_heading_is_checked(self):
        for path in sorted((self.root / "docs/ai").rglob("*.md")):
            if path.name == "code-map.md":
                continue
            original = path.read_text(encoding="utf-8")
            for heading, _ in validator.sections(original):
                with self.subTest(file=path.name, heading=heading):
                    path.write_text(original.replace(heading, heading + "已改名", 1), encoding="utf-8")
                    self.assertEqual(validator.validate(self.root)["status"], "failed")
            path.write_text(original, encoding="utf-8")

    def test_correct_title_with_missing_overview_tables_is_rejected(self):
        path = self.root / "AGENTS.md"
        text = path.read_text(encoding="utf-8")
        start = text.index("## 项目概览")
        end = text.index("## 质量与操作边界", start)
        path.write_text(text[:start] + "## 项目概览\n\n仅有业务说明，没有概览表格。\n\n" + text[end:], encoding="utf-8")
        self.assertTrue(any(e["error"] == "overview technology/module table skeleton missing" for e in validator.validate(self.root)["errors"]))

    def test_common_body_changes_are_rejected(self):
        path = self.root / "AGENTS.md"
        original = path.read_text(encoding="utf-8")
        path.write_text(original.replace("用一次目录列举确认", "自行检查确认"), encoding="utf-8")
        self.assertTrue(any(e["error"] == "common section differs from verbatim template" for e in validator.validate(self.root)["errors"]))

    def test_common_rule_documents_cannot_be_rewritten_with_same_titles(self):
        for relative in ('test/test-conventions.md', 'review/review.md'):
            path = self.root / 'docs/ai' / relative
            original = path.read_bytes()
            path.write_bytes(original + b'\nrewritten rule\n')
            self.assertTrue(any(e['error'] == 'common rule document differs from verbatim template' for e in validator.validate(self.root)['errors']))
            path.write_bytes(original)

    def test_entry_templates_have_the_same_fixed_headings(self):
        expected = validator.ENTRY_HEADINGS
        for name in ("generic-project-docs", "project-docs"):
            path = BUNDLE / "assets" / name / "AGENTS.md"
            self.assertEqual([r[0] for r in validator.sections(path.read_text(encoding="utf-8"))][1:], expected)

    def test_rewritten_heading_is_rejected(self):
        path = self.root / "docs/ai/architecture/boundaries.md"
        path.write_text(path.read_text(encoding="utf-8").replace("## 1. 系统整体形态", "## 约束采集"), encoding="utf-8")
        self.assertEqual(validator.validate(self.root)["status"], "failed")

    def test_missing_reordered_and_demoted_sections_are_rejected(self):
        path = self.root / "docs/ai/conventions/database-conventions.md"
        original = path.read_text(encoding="utf-8")
        for changed in [original.replace("## SQL 交付流程", "SQL 交付流程"),
                        original.replace("## SQL 交付流程", "### SQL 交付流程"),
                        original.replace("## SQL 交付流程", "## 数据源与方言")]:
            # Duplicate, missing and demoted sections must all fail.
            path.write_text(changed, encoding="utf-8")
            self.assertEqual(validator.validate(self.root)["status"], "failed")
        chunks = original.split("## ")
        chunks[1], chunks[2] = chunks[2], chunks[1]
        path.write_text("## ".join(chunks), encoding="utf-8")
        self.assertEqual(validator.validate(self.root)["status"], "failed")

    def test_empty_section_and_unfilled_slot_are_rejected(self):
        self.map.write_text("# 代码地图\n\n## {{MODULE_NAME}}（职责）\n\n## 资源与 SQL\n\n无 SQL。\n", encoding="utf-8")
        errors = validator.validate(self.root)["errors"]
        self.assertTrue(any(e["error"] == "unfilled template slot" for e in errors))
        self.assertTrue(any(e["error"] == "empty section" for e in errors))

    def test_fenced_headings_are_content(self):
        with self.map.open("a", encoding="utf-8") as stream:
            stream.write("\n```sh\n# example command\n## not a section\n```\n")
        self.assertEqual(validator.validate(self.root)["status"], "passed")

    def test_generic_keeps_reference_topics(self):
        generic = BUNDLE / "assets/generic-project-docs/docs/ai"
        reference = BUNDLE / "assets/project-docs/docs/ai"
        for relative in ["architecture/boundaries.md", "conventions/database-conventions.md",
                         "test/test-conventions.md", "review/review.md"]:
            headings = lambda p: [row[0] for row in validator.sections(p.read_text(encoding="utf-8"))]
            self.assertEqual(headings(generic / relative), headings(reference / relative))
        general = [r[0] for r in validator.sections((generic / "conventions/language-conventions.md").read_text(encoding="utf-8"))]
        java = [r[0] for r in validator.sections((reference / "conventions/java-conventions.md").read_text(encoding="utf-8"))]
        self.assertEqual(general[1:], java[1:])

    def test_snapshot_reference_structure_passes(self):
        target = self.root / "snapshot"
        shutil.copytree(BUNDLE / "assets/project-docs", target)
        self.assertEqual(validator.validate(target, "snapshot")["status"], "passed")


if __name__ == "__main__":
    unittest.main()
