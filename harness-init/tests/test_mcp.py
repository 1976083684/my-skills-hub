"""Offline tests of the actual project-local MCP installer; no global files/network."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

BUNDLE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("harness_test_install_mcp", BUNDLE / "scripts/install_mcp.py")
MCP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MCP)


class McpInstallationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mcp-install-test-")
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        self.commands = []
        self.client_patch = patch.object(MCP, "detect_client_config", return_value=(False, "isolated client"))
        self.client_patch.start()

    def tearDown(self):
        self.client_patch.stop()
        self.temp.cleanup()

    def arguments(self, **changes):
        values = dict(project_root=str(self.project), client="codex", mode="skills", dry_run=False,
                      detect_only=False, timeout=20)
        values.update(changes)
        return argparse.Namespace(**values)

    def fake_run(self, command, cwd=None, timeout=60):
        self.commands.append(command)
        if "ci" in command:
            entry = self.project / MCP.RUNTIME_RELATIVE / MCP.ENTRY_RELATIVE
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.write_text("// isolated mocked runtime", encoding="utf-8")
        return 0, "isolated test output"

    def install(self, **changes):
        with patch.object(MCP, "tool", side_effect=lambda name: "/fixture/" + name), patch.object(MCP, "run", side_effect=self.fake_run):
            return MCP.install(self.arguments(**changes), bundle=BUNDLE)

    def put(self, relative, content):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def snapshot(self):
        return {path.relative_to(self.project).as_posix(): path.read_bytes()
                for path in self.project.rglob("*") if path.is_file()}

    def test_codex_local_registration_and_collaboration_preserves_files(self):
        files = {"AGENTS.md": "personal rules", "docs/ai/existing.md": "existing doc", ".gitignore": "*.local\n", "src/Main.java": "existing source"}
        for name, content in files.items():
            self.put(name, content)
        before = self.snapshot()
        result, code = self.install()
        self.assertEqual((code, result["status"]), (0, "runtime_ready"))
        self.assertTrue(result["runtimeVerified"])
        self.assertFalse(result["sessionReady"])
        self.assertTrue(result["reloadRequired"])
        config = tomllib.loads((self.project / ".codex/config.toml").read_text())
        self.assertEqual(config["mcp_servers"]["playwright"]["command"], "node")
        for name, data in before.items():
            self.assertEqual((self.project / name).read_bytes(), data)

    def test_client_profiles_declare_supported_ai_tools(self):
        self.assertEqual(set(MCP.CLIENT_PROFILES), {"project", "claude", "codex"})
        self.assertEqual(MCP.CLIENT_PROFILES["project"]["config_path"], ".mcp.json")
        self.assertEqual(MCP.CLIENT_PROFILES["codex"]["format"], "toml")
        self.assertEqual(MCP.client_names("both"), ["codex", "claude"])

    def test_project_client_runs_without_tomllib(self):
        with patch.object(MCP, "tomllib", None):
            result, code = self.install(client="project")
        self.assertEqual((code, result["status"]), (0, "runtime_ready"))

    def test_codex_client_requires_tomllib(self):
        with patch.object(MCP, "tomllib", None):
            result, code = self.install(client="codex")
        self.assertEqual((code, result["status"]), (2, "failed"))
        self.assertIn("3.11", result["message"])
        self.assertFalse((self.project / ".codex/config.toml").exists())

    def test_project_client_uses_project_mcp_json_without_tool_config(self):
        files = {"AGENTS.md": "personal rules", ".mcp.json": '{"mcpServers":{"existing":{"command":"keep"}}}\n'}
        for name, content in files.items():
            self.put(name, content)
        result, code = self.install(client="project")
        self.assertEqual((code, result["status"]), (0, "runtime_ready"))
        self.assertEqual(result["client"], "project")
        config = json.loads((self.project / ".mcp.json").read_text())
        self.assertEqual(config["mcpServers"]["existing"], {"command": "keep"})
        self.assertIn("playwright", config["mcpServers"])
        self.assertFalse((self.project / ".codex").exists())
        self.assertIn(".mcp.json", result["changed"])

    def test_codex_append_keeps_original_bytes(self):
        original = b'# existing comment\r\nmodel = "existing"\r\n[mcp_servers.other]\r\ncommand = "other"\r\n'
        path = self.project / ".codex/config.toml"
        path.parent.mkdir()
        path.write_bytes(original)
        result, code = self.install()
        self.assertEqual(code, 0)
        self.assertTrue(path.read_bytes().startswith(original))
        document = tomllib.loads(path.read_text())
        self.assertEqual(document["model"], "existing")
        self.assertEqual(document["mcp_servers"]["other"]["command"], "other")

    def test_claude_merge_preserves_other_services_and_fields(self):
        original = {"custom": [1, 2], "mcpServers": {"other": {"url": "https://example.invalid/service", "headers": {"custom": "fixture"}}}}
        path = self.put(".mcp.json", json.dumps(original))
        result, code = self.install(client="claude")
        self.assertEqual(code, 0)
        document = json.loads(path.read_text())
        self.assertEqual(document["custom"], original["custom"])
        self.assertEqual(document["mcpServers"]["other"], original["mcpServers"]["other"])
        self.assertIn("playwright", document["mcpServers"])

    def test_both_clients_registered(self):
        result, code = self.install(client="both")
        self.assertEqual(code, 0)
        self.assertEqual(len([row for row in result["configs"] if row["added"]]), 2)
        self.assertTrue((self.project / ".mcp.json").is_file())
        self.assertTrue((self.project / ".codex/config.toml").is_file())

    def test_repeat_install_is_idempotent(self):
        self.install(client="both")
        before = self.snapshot()
        result, code = self.install(client="both")
        self.assertEqual(code, 0)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(result["changed"])
        self.assertEqual(sum("ci" in command for command in self.commands), 1)

    def test_existing_codex_declaration_preserved_without_runtime_claim(self):
        path = self.put(".codex/config.toml", '[mcp_servers.playwright]\ncommand="custom"\nenabled=false\n')
        before = path.read_bytes()
        with patch.object(MCP, "tool", return_value=None):
            result, code = MCP.install(self.arguments(), bundle=BUNDLE)
        self.assertEqual((code, result["status"]), (0, "configured"))
        self.assertEqual(before, path.read_bytes())
        self.assertFalse(result["runtimeVerified"])
        self.assertFalse((self.project / ".harness").exists())

    def test_existing_claude_alias_preserved(self):
        path = self.put(".mcp.json", '{"mcpServers":{"browser":{"command":"npx","args":["@playwright/mcp@0.0.85"]}}}')
        before = path.read_bytes()
        result, code = self.install(client="claude")
        self.assertEqual((code, result["status"]), (0, "configured"))
        self.assertEqual(before, path.read_bytes())
        self.assertFalse(result["changed"])

    def test_client_level_declaration_reused_without_global_write(self):
        with patch.object(MCP, "detect_client_config", return_value=(True, "existing declaration")):
            result, code = self.install()
        self.assertEqual((code, result["status"]), (0, "configured"))
        self.assertEqual(result["configs"][0]["scope"], "client")
        self.assertFalse(self.snapshot())

    def test_runtime_only_is_registered_without_npm(self):
        self.put((MCP.RUNTIME_RELATIVE / MCP.ENTRY_RELATIVE).as_posix(), "// existing runtime")
        result, code = self.install()
        self.assertEqual((code, result["status"]), (0, "runtime_ready"))
        self.assertFalse(any("ci" in command for command in self.commands))
        self.assertTrue((self.project / ".codex/config.toml").is_file())

    def test_parent_installer_can_own_ignore_policy(self):
        self.put(".gitignore", "custom-ignore\n")
        result, code = self.install(mode="full", manage_ignore=False)
        self.assertEqual(code, 0)
        self.assertEqual((self.project / ".gitignore").read_text(), "custom-ignore\n")

    def test_all_profiles_avoid_global_configuration_reads(self):
        self.client_patch.stop()
        try:
            with patch.object(Path, "home", side_effect=AssertionError("global home read")), patch.object(MCP, "run", side_effect=AssertionError("client CLI read")):
                for profile in MCP.CLIENT_PROFILES:
                    self.assertFalse(MCP.detect_client_config(self.project, profile)[0])
        finally:
            self.client_patch.start()

    def test_full_adds_ignore_but_skills_does_not(self):
        result, code = self.install(mode="full")
        self.assertEqual(code, 0)
        self.assertIn("/.harness/", (self.project / ".gitignore").read_text())

    def test_dry_run_never_writes_or_runs_npm(self):
        result, code = self.install(dry_run=True)
        self.assertEqual((code, result["status"]), (0, "planned"))
        self.assertFalse(self.snapshot())
        self.assertFalse(any("ci" in command for command in self.commands))

    def test_detect_only_reports_missing_without_writes(self):
        result, code = self.install(detect_only=True)
        self.assertEqual((code, result["status"]), (0, "missing"))
        self.assertFalse(self.snapshot())
        self.assertFalse(any("ci" in command for command in self.commands))

    def test_missing_tools_is_blocked_and_nonzero(self):
        with patch.object(MCP, "tool", return_value=None):
            result, code = MCP.install(self.arguments(), bundle=BUNDLE)
        self.assertEqual((code, result["status"]), (3, "blocked"))
        self.assertFalse(self.snapshot())

    def test_malformed_toml_rejected_before_install(self):
        self.put(".codex/config.toml", "invalid = [")
        before = self.snapshot()
        result, code = self.install()
        self.assertEqual((code, result["status"]), (2, "failed"))
        self.assertEqual(before, self.snapshot())
        self.assertFalse(self.commands)

    def test_invalid_json_other_client_prevents_partial_install(self):
        self.put(".mcp.json", "{")
        before = self.snapshot()
        result, code = self.install(client="both")
        self.assertEqual(code, 2)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(self.commands)

    def test_non_object_server_table_rejected(self):
        self.put(".mcp.json", '{"mcpServers": []}')
        result, code = self.install(client="claude")
        self.assertEqual(code, 2)
        self.assertFalse((self.project / ".harness").exists())

    def test_non_object_server_declaration_rejected(self):
        self.put(".mcp.json", '{"mcpServers":{"playwright":null}}')
        result, code = self.install(client="claude")
        self.assertEqual(code, 2)
        self.assertFalse((self.project / ".harness").exists())

    def test_runtime_asset_conflict_preserved(self):
        path = self.put(".harness/browser-mcp/package.json", '{"custom":true}')
        result, code = self.install()
        self.assertEqual(code, 2)
        self.assertEqual(path.read_text(), '{"custom":true}')
        self.assertFalse(any("ci" in command for command in self.commands))

    def test_existing_incomplete_node_modules_preserved(self):
        path = self.put(".harness/browser-mcp/node_modules/other/user.txt", "keep")
        result, code = self.install()
        self.assertEqual(code, 2)
        self.assertEqual(path.read_text(), "keep")
        self.assertFalse(any("ci" in command for command in self.commands))

    def test_npm_failure_does_not_register_clients(self):
        with patch.object(MCP, "tool", side_effect=lambda name: "/fixture/" + name), patch.object(MCP, "run", return_value=(1, "fixture failure")):
            result, code = MCP.install(self.arguments(client="both"), bundle=BUNDLE)
        self.assertEqual((code, result["status"]), (2, "failed"))
        self.assertFalse((self.project / ".codex/config.toml").exists())
        self.assertFalse((self.project / ".mcp.json").exists())

    def test_existing_runtime_failure_not_repaired(self):
        self.put((MCP.RUNTIME_RELATIVE / MCP.ENTRY_RELATIVE).as_posix(), "existing broken runtime")
        before = self.snapshot()
        with patch.object(MCP, "tool", side_effect=lambda name: "/fixture/" + name), patch.object(MCP, "run", return_value=(1, "fixture runtime failure")):
            result, code = MCP.install(self.arguments(), bundle=BUNDLE)
        self.assertEqual(code, 2)
        self.assertEqual(before, self.snapshot())

    def test_configuration_race_not_overwritten(self):
        def racing_run(command, cwd=None, timeout=60):
            answer = self.fake_run(command, cwd, timeout)
            if "--help" in command:
                self.put(".codex/config.toml", 'model="changed-by-user"\n')
            return answer
        with patch.object(MCP, "tool", side_effect=lambda name: "/fixture/"+name), patch.object(MCP, "run", side_effect=racing_run):
            result, code = MCP.install(self.arguments(), bundle=BUNDLE)
        self.assertEqual(code, 2)
        self.assertEqual((self.project/".codex/config.toml").read_text(), 'model="changed-by-user"\n')

    def test_destination_symlink_escape_rejected(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        link = self.project / ".codex"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError as error:
            if os.name != "nt":
                self.skipTest("OS does not permit symlink fixtures: " + str(error))
            junction = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)],
                                      capture_output=True, text=True, errors="replace")
            if junction.returncode != 0:
                self.skipTest("OS permits neither symlink nor junction fixtures")
        result, code = self.install()
        self.assertEqual(code, 2)
        self.assertFalse(list(outside.iterdir()))
        self.assertFalse(any("ci" in command for command in self.commands))


if __name__ == "__main__":
    unittest.main()
