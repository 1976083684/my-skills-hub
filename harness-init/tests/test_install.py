"""Exercise actual bundle installation in temporary projects, without network or credentials."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

BUNDLE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('tested_bundle_installer', BUNDLE/'scripts/install_bundle.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def snapshot(directory):
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob('*') if p.is_file()}


class BundleInstallTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='harness-kit-test-')
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.project = self.base/'target'

    def install(self, **values):
        options = dict(project_root=str(self.project), client='codex', mode='full', baseline='snapshot',
                       mcp='skip', timeout=20, dry_run=False, overwrite_skills=False,
                       skills='all', check=False, normalize=False)
        options.update(values)
        return installer.install(argparse.Namespace(**options), bundle=BUNDLE)

    def test_snapshot_is_byte_exact_and_local_bridge_runs(self):
        result, code = self.install()
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'installed')
        manifest, assets, bootstrap = installer.read_bundle(BUNDLE)
        for path, data in assets.items():
            if path.startswith('assets/project-docs/'):
                self.assertEqual((self.project/path.removeprefix('assets/project-docs/')).read_bytes(), data)
            elif path.startswith('assets/skills/'):
                self.assertEqual((self.project/'.agents/skills'/path.removeprefix('assets/skills/')).read_bytes(), data)
        copied = self.project/'.agents/skills/harness-init'
        self.assertEqual((copied/'bundle-manifest.json').read_bytes(), (BUNDLE/'bundle-manifest.json').read_bytes())
        self.assertEqual(installer.read_bundle(copied)[0], manifest)
        self.assertTrue(result['stages'][2]['localReady'])
        env = self.project/'.agents/skills/weknora-cli/.weknora.env'
        self.assertTrue(env.is_file())
        text = env.read_text(encoding='utf-8')
        self.assertIn('WEKNORA_API_KEY=××××', text)
        self.assertNotIn('sk-', text)
        self.assertFalse(result['stages'][2]['configurationConfigured'])
        self.assertEqual(result['stages'][2]['configurationAction'], 'fill_placeholders')

    def test_generic_does_not_claim_hmg_project_facts(self):
        result, code = self.install(baseline='generic')
        self.assertEqual(code, 0)
        entry = (self.project/'AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('target', entry)
        for value in ['HMG', 'Nacos', 'hmg-cms-customer', '{{PROJECT_NAME}}', 'java-conventions']:
            self.assertNotIn(value, entry)
        self.assertTrue((self.project/'docs/ai/conventions/language-conventions.md').is_file())
        self.assertFalse((self.project/'docs/ai/conventions/java-conventions.md').exists())
        self.assertEqual(result['baseline'], 'generic')

    def test_generic_defers_to_existing_language_conventions(self):
        self.project.mkdir()
        conventions = self.project/'docs/ai/conventions'
        conventions.mkdir(parents=True)
        (conventions/'java-conventions.md').write_bytes(b'# Java conventions\n')
        result, code = self.install(baseline='generic')
        self.assertEqual(code, 0)
        self.assertFalse((conventions/'language-conventions.md').exists())
        entry = (self.project/'AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('docs/ai/conventions/java-conventions.md', entry)
        self.assertNotIn('docs/ai/conventions/language-conventions.md', entry)

    def test_auto_recognizes_same_maven_project(self):
        self.project.mkdir()
        artifact = installer.read_bundle(BUNDLE)[0]['project_identity']['maven_artifact_id']
        (self.project/'pom.xml').write_text('<project><artifactId>'+artifact+'</artifactId></project>')
        result, code = self.install(baseline='auto', dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(result['baseline'], 'snapshot')

    def test_auto_uses_generic_for_unknown_empty_project(self):
        result, _ = self.install(baseline='auto', dry_run=True)
        self.assertEqual(result['baseline'], 'generic')

    def test_collaboration_keeps_all_preexisting_project_files(self):
        originals = {'AGENTS.md': b'custom rules\r\n', 'docs/ai/test/test-conventions.md': b'custom quality',
                     '.gitignore': b'custom-ignore\r\n', 'src/main/Application.java': b'user source',
                     'README.md': b'user readme', '.mcp.json': b'{"mcpServers":{"existing":{"command":"keep"}}}'}
        for relative, data in originals.items():
            path = self.project/relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        result, code = self.install(mode='skills')
        self.assertEqual(code, 0)
        for relative, data in originals.items():
            expected = data + b'/.agents/\r\n' if relative == '.gitignore' else data
            self.assertEqual((self.project/relative).read_bytes(), expected)
        self.assertEqual(result['stages'][0]['status'], 'skipped')
        self.assertFalse(any(p['path'].startswith('docs/') or p['path'] == 'AGENTS.md' for p in result['files']))

    def test_full_preserves_existing_rules(self):
        self.project.mkdir()
        (self.project/'AGENTS.md').write_bytes(b'keep custom rules')
        result, code = self.install()
        self.assertEqual(code, 0)
        self.assertEqual((self.project/'AGENTS.md').read_bytes(), b'keep custom rules')
        self.assertEqual(result['status'], 'partial')
        self.assertIn('AGENTS.md', result['preservedDocuments'])

    def test_first_install_creates_agents_and_ignores_it(self):
        result, code = self.install(baseline='generic')
        self.assertEqual(code, 0)
        self.assertTrue((self.project/'.agents/skills').is_dir())
        ignore = (self.project/'.gitignore').read_bytes()
        self.assertIn(b'/.agents/\n', ignore)
        self.assertIn(b'/docs/ai/.work/\n', ignore)

    def test_skills_first_install_adds_only_agents_ignore(self):
        result, code = self.install(mode='skills')
        self.assertEqual(code, 0)
        self.assertEqual((self.project/'.gitignore').read_bytes(), b'/.agents/\n')

    def test_existing_agents_keeps_gitignore_untouched(self):
        (self.project/'.agents/skills').mkdir(parents=True)
        (self.project/'.gitignore').write_bytes(b'custom-ignore\n')
        result, code = self.install(baseline='generic')
        self.assertEqual(code, 0)
        self.assertEqual((self.project/'.gitignore').read_bytes(), b'custom-ignore\n')

    def test_skill_subset_skips_knowledge_bridge(self):
        result, code = self.install(baseline='generic', skills='development-workflow')
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'partial')
        entry = (self.project/'AGENTS.md').read_text(encoding='utf-8')
        self.assertNotIn('任务结束知识沉淀', entry)
        self.assertIn('development-workflow', entry)
        startup = entry.split('## 会话启动技能检查', 1)[1].split('\n## ', 1)[0]
        self.assertNotIn('knowledge-sediment', startup)
        self.assertNotIn('weknora-cli', startup)
        self.assertIn('不自动加载或获取知识技能', startup)
        self.assertFalse((self.project/'.agents/skills/knowledge-sediment').exists())
        self.assertFalse((self.project/'.agents/skills/weknora-cli').exists())
        knowledge = next(stage for stage in result['stages'] if stage['id'] == 'knowledge_bridge')
        self.assertEqual(knowledge['status'], 'not_selected')
        self.assertTrue(knowledge['localReady'])

    def test_generic_install_reports_adaptation_and_has_overview_heading(self):
        result, code = self.install(baseline='generic')
        self.assertEqual(code, 0)
        entry = (self.project/'AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('## 项目概览', entry)
        self.assertNotIn('## 项目事实', entry)
        self.assertEqual(result['documentValidation']['status'], 'failed')
        self.assertEqual(result['contentReview'], 'required')
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['stages'][-1]['status'], 'incomplete')

    def test_wrong_existing_entry_is_preserved_and_reported_by_install_and_check(self):
        self.install()
        path = self.project/'AGENTS.md'
        old = path.read_text(encoding='utf-8').replace('## 项目概览', '## 项目事实')
        path.write_text(old, encoding='utf-8')
        before = path.read_bytes()
        result, code = self.install()
        self.assertEqual(code, 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(result['status'], 'partial')
        self.assertTrue(any(e['file'] == 'AGENTS.md' for e in result['documentValidation']['errors']))
        snapshot_before = snapshot(self.project)
        check, _ = self.install(check=True)
        self.assertTrue(any(e['code'] == 'document_structure' and e['path'] == 'AGENTS.md' for e in check['issues']))
        self.assertEqual(snapshot_before, snapshot(self.project))

    def test_same_directory_name_does_not_copy_unrelated_snapshot(self):
        manifest = installer.read_bundle(BUNDLE)[0]
        target = self.base/manifest['project_identity']['repo_name']
        target.mkdir()
        self.assertEqual(installer.select_baseline(target, manifest, 'auto'), 'generic')

    def test_knowledge_sediment_requires_cli(self):
        with self.assertRaisesRegex(ValueError, 'requires weknora-cli'):
            self.install(skills='knowledge-sediment')
        self.assertFalse(self.project.exists())

    def test_skills_mode_skips_document_structure_without_writing_rules(self):
        result, code = self.install(mode='skills')
        self.assertEqual(code, 0)
        self.assertEqual(result['documentValidation']['status'], 'skipped')
        self.assertFalse((self.project/'AGENTS.md').exists())

    def test_generic_installed_kit_generates_correct_entry_in_next_project(self):
        self.install(baseline='generic')
        third = self.base/'copied'
        script = self.project/'.agents/skills/harness-init/scripts/install_bundle.py'
        run = subprocess.run([sys.executable, '-B', str(script), '--project-root', str(third),
                              '--baseline', 'generic', '--mcp', 'skip'], capture_output=True, text=True,
                             encoding='utf-8', env={**os.environ, 'PYTHONUTF8': '1'})
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        entry = (third/'AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('## 项目概览', entry)
        self.assertNotIn('## 项目事实', entry)
        self.assertEqual(json.loads(run.stdout)['status'], 'partial')

    def test_generic_topic_drift_is_rejected_before_install_with_matching_hash(self):
        copied = self.base/'invalid-topic'
        shutil.copytree(BUNDLE, copied, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        path = copied/'assets/generic-project-docs/docs/ai/architecture/boundaries.md'
        path.write_text(path.read_text(encoding='utf-8').replace('## 1. 系统整体形态', '## 约束采集'), encoding='utf-8')
        manifest_path = copied/'bundle-manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['files'][path.relative_to(copied).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'document skeleton'):
            installer.read_bundle(copied)

    def test_invalid_template_is_rejected_even_with_matching_hash(self):
        copied = self.base/'invalid-skeleton'
        shutil.copytree(BUNDLE, copied, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        path = copied/'assets/generic-project-docs/AGENTS.md'
        path.write_text(path.read_text(encoding='utf-8').replace('## 项目概览', '## 项目事实'), encoding='utf-8')
        manifest_path = copied/'bundle-manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['files'][path.relative_to(copied).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'document skeleton'):
            installer.read_bundle(copied)

    def test_skills_check_does_not_require_project_docs(self):
        self.install(mode='skills')
        before = snapshot(self.project)
        result, code = self.install(mode='skills', check=True)
        self.assertEqual(code, 0)
        self.assertFalse(any(e['code'] in ('missing_document', 'document_structure') for e in result['issues']))
        self.assertEqual(result['status'], 'issues_found')
        self.assertEqual({e['code'] for e in result['issues']}, {'weknora_placeholders'})
        self.assertEqual(snapshot(self.project), before)

    def test_check_includes_missing_installer_and_mcp_without_writes(self):
        self.project.mkdir()
        before = snapshot(self.project)
        result, code = self.install(check=True, client='project', mcp='detect')
        self.assertEqual(code, 0)
        codes = {issue['code'] for issue in result['issues']}
        self.assertIn('bootstrap_create', codes)
        self.assertIn('mcp_missing', codes)
        self.assertEqual(result['status'], 'issues_found')
        self.assertEqual(snapshot(self.project), before)

    def test_java_generic_installs_exact_java_pair_without_language_fallback(self):
        self.project.mkdir()
        (self.project/'pom.xml').write_text('<project><artifactId>DMS</artifactId></project>', encoding='utf-8')
        result, code = self.install(baseline='generic')
        self.assertEqual(code, 0)
        self.assertEqual(result['conventionProfile'], 'java')
        for name in ('java-conventions.md', 'database-conventions.md'):
            self.assertEqual((self.project/'docs/ai/conventions'/name).read_bytes(),
                             (BUNDLE/'assets/project-docs/docs/ai/conventions'/name).read_bytes())
        self.assertFalse((self.project/'docs/ai/conventions/language-conventions.md').exists())
        entry = (self.project/'AGENTS.md').read_bytes()
        self.assertIn(b'docs/ai/conventions/java-conventions.md', entry)
        anchor = '## 质量与操作边界'.encode()
        reference = (BUNDLE/'assets/project-docs/AGENTS.md').read_bytes()
        self.assertEqual(entry[entry.index(anchor):], reference[reference.index(anchor):])

    def test_java_source_and_gradle_detection_and_generic_override(self):
        self.project.mkdir()
        validator = installer.document_validator(BUNDLE)
        source = self.project/'src/main/java/Example.java'
        source.parent.mkdir(parents=True)
        source.write_text('class Example {}', encoding='utf-8')
        self.assertEqual(validator.selected_profile(self.project), 'java')
        self.assertEqual(validator.selected_profile(self.project, 'generic'), 'generic')
        other = self.base/'gradle'
        other.mkdir()
        (other/'build.gradle').write_text("plugins { id 'java' }", encoding='utf-8')
        self.assertEqual(validator.selected_profile(other), 'java')
        (other/'build.gradle').write_text("plugins { id 'org.jetbrains.kotlin.jvm' }", encoding='utf-8')
        self.assertEqual(validator.selected_profile(other), 'generic')

    def test_old_language_document_is_preserved_but_flagged_for_java(self):
        self.project.mkdir()
        (self.project/'pom.xml').write_text('<project/>', encoding='utf-8')
        old = self.project/'docs/ai/conventions/language-conventions.md'
        old.parent.mkdir(parents=True)
        old.write_text('existing user document', encoding='utf-8')
        result, code = self.install(baseline='generic')
        self.assertEqual(code, 0)
        self.assertEqual(old.read_text(encoding='utf-8'), 'existing user document')
        self.assertTrue(any('legacy generic convention' in e['error'] for e in result['documentValidation']['errors']))

    def test_existing_java_rule_changes_are_reported_without_overwrite(self):
        self.project.mkdir()
        (self.project/'pom.xml').write_text('<project/>', encoding='utf-8')
        self.install(baseline='generic')
        path = self.project/'docs/ai/conventions/java-conventions.md'
        path.write_bytes(path.read_bytes() + b'\ncustom change\n')
        before = path.read_bytes()
        result, _ = self.install(baseline='generic')
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(any(e['error'] == 'convention content differs from verbatim profile' for e in result['documentValidation']['errors']))

    def test_java_legacy_mapping_retains_java_filename(self):
        self.assertEqual(installer.canonical_doc('docs/ai/conventions/java.md', 'generic', 'java'),
                         'docs/ai/conventions/java-conventions.md')
        self.assertEqual(installer.canonical_doc('docs/ai/conventions/java.md', 'generic', 'generic'),
                         'docs/ai/conventions/language-conventions.md')

    def test_unknown_skill_subset_rejected(self):
        with self.assertRaises(ValueError):
            installer.parse_skills('unknown-skill', {'skills': list(installer.SKILL_NAMES)})

    def test_check_reports_legacy_document_without_writes(self):
        self.project.mkdir()
        legacy = self.project/'docs/ai/review.md'
        legacy.parent.mkdir(parents=True)
        legacy.write_bytes(b'legacy review rules')
        before = snapshot(self.project)
        result, code = self.install(check=True)
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'issues_found')
        self.assertIn('legacy_document', {item['code'] for item in result['issues']})
        self.assertEqual(snapshot(self.project), before)
        self.assertFalse((self.project/'docs/ai/review/review.md').exists())

    def test_normalize_archives_legacy_and_installs_canonical(self):
        self.project.mkdir()
        legacy = self.project/'docs/ai/review.md'
        legacy.parent.mkdir(parents=True)
        legacy.write_bytes(b'legacy review rules')
        result, code = self.install(normalize=True)
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'installed')
        self.assertFalse(legacy.exists())
        canonical = self.project/'docs/ai/review/review.md'
        self.assertTrue(canonical.is_file())
        archived = next(item for item in result['normalized'] if item['path'] == 'docs/ai/review.md')
        self.assertTrue(archived['archived'])
        self.assertEqual((self.project/archived['archived']).read_bytes(), b'legacy review rules')

    def test_dry_run_does_not_create_project(self):
        result, code = self.install(dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'planned')
        self.assertFalse(self.project.exists())

    def test_repeat_install_changes_no_bytes(self):
        self.install()
        before = snapshot(self.project)
        result, code = self.install()
        self.assertEqual(code, 0)
        self.assertEqual(snapshot(self.project), before)
        self.assertFalse(any(item['action'] in ('create', 'update') for item in result['files']))

    def test_existing_credentials_never_overwritten(self):
        credential = self.project/'.agents/skills/weknora-cli/.weknora.env'
        credential.parent.mkdir(parents=True)
        credential.write_bytes(b'WEKNORA_API_KEY=synthetic-test-value\n')
        before = credential.read_bytes()
        result, code = self.install(mode='skills')
        self.assertEqual(code, 0)
        self.assertEqual(credential.read_bytes(), before)
        self.assertTrue(result['stages'][2]['configurationPresent'])
        self.assertTrue(result['stages'][2]['configurationConfigured'])
        self.assertEqual(result['stages'][2]['configurationAction'], 'review_existing')
        self.assertEqual(result['stages'][2]['remoteStatus'], 'not_verified')

    def test_different_skill_version_preserved_as_whole(self):
        entry = self.project/'.agents/skills/development-workflow/SKILL.md'
        entry.parent.mkdir(parents=True)
        entry.write_bytes(b'user modified workflow')
        result, code = self.install(mode='skills')
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(entry.read_bytes(), b'user modified workflow')
        self.assertFalse((entry.parent/'templates').exists())

    def test_explicit_update_backs_up_existing_skill(self):
        entry = self.project/'.agents/skills/development-workflow/SKILL.md'
        entry.parent.mkdir(parents=True)
        entry.write_bytes(b'old workflow')
        result, code = self.install(mode='skills', overwrite_skills=True)
        self.assertEqual(code, 0)
        self.assertNotEqual(entry.read_bytes(), b'old workflow')
        self.assertTrue(any((self.project/p).read_bytes() == b'old workflow' for p in result['backups']))

    def test_installed_kit_can_initialize_third_project(self):
        self.install()
        copied = self.project/'.agents/skills/harness-init'
        third = self.base/'third'
        result = subprocess.run([sys.executable, '-B', str(copied/'scripts/install_bundle.py'),
                                 '--project-root', str(third), '--mode', 'full', '--baseline', 'snapshot', '--mcp', 'skip'],
                                env={**os.environ, 'PYTHONUTF8': '1'}, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertEqual((third/'AGENTS.md').read_bytes(), (self.project/'AGENTS.md').read_bytes())
        installer.read_bundle(third/'.agents/skills/harness-init')

    def test_claude_routes_to_project_local_skills(self):
        result, code = self.install(client='claude', baseline='generic')
        self.assertEqual(code, 0)
        self.assertIn('.claude/skills', (self.project/'AGENTS.md').read_text(encoding='utf-8'))
        self.assertTrue((self.project/'.claude/skills/development-workflow/SKILL.md').is_file())
        self.assertTrue(result['stages'][2]['localReady'])
        installer.read_bundle(self.project/'.claude/skills/harness-init')

    def test_both_clients_install_without_manifest_translation(self):
        _, code = self.install(client='both', mode='skills')
        self.assertEqual(code, 0)
        for directory in ['.agents/skills', '.claude/skills']:
            installer.read_bundle(self.project/directory/'harness-init')
            self.assertTrue((self.project/directory/'knowledge-sediment/sediment.py').exists())

    def test_tampered_asset_rejected_before_target_writes(self):
        copied = self.base/'tampered'
        shutil.copytree(BUNDLE, copied, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        path = copied/'assets/skills/development-workflow/SKILL.md'
        path.write_bytes(path.read_bytes()+b' tampered')
        options = argparse.Namespace(project_root=str(self.project), client='codex', mode='full', baseline='snapshot',
                                     mcp='skip', timeout=20, dry_run=False, overwrite_skills=False)
        with self.assertRaises(ValueError):
            installer.install(options, copied)
        self.assertFalse(self.project.exists())

    def test_invalid_manifest_paths_rejected(self):
        for value in ['.', '../outside', '/outside', 'C:/outside', 'a\\b', 'assets/.weknora.env']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                installer.safe_relative(value)


if __name__ == '__main__':
    unittest.main()
