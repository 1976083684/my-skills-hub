#!/usr/bin/env python3
"""Install a verified project-local Harness kit (Python 3.9+, standard library only)."""
import argparse
from datetime import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET

SKILL_NAMES = ('development-workflow', 'knowledge-sediment', 'weknora-cli')
KNOWLEDGE_SKILLS = ('knowledge-sediment', 'weknora-cli')
# 技能安装目录：project/codex 共用项目内 .agents/skills；claude 可用 .claude/skills。
CLIENT_ROOTS = {'project': '.agents/skills', 'codex': '.agents/skills', 'claude': '.claude/skills'}
BOTH_CLIENTS = ('codex', 'claude')
IGNORE_LINES = (b'/docs/ai/.work/', b'/.harness/', b'**/.weknora.env', b'**/__pycache__/', b'*.pyc')
KNOWLEDGE_HEADING = '## 任务结束知识沉淀（必做）'
LEGACY_DOCS = {
    'docs/ai/review.md': 'docs/ai/review/review.md',
    'docs/ai/test.md': 'docs/ai/test/test-conventions.md',
    'docs/ai/test-conventions.md': 'docs/ai/test/test-conventions.md',
    'docs/ai/code-map.md': 'docs/ai/architecture/code-map.md',
    'docs/ai/boundaries.md': 'docs/ai/architecture/boundaries.md',
    'docs/ai/architecture.md': 'docs/ai/architecture/boundaries.md',
    'docs/ai/conventions/java.md': 'docs/ai/conventions/java-conventions.md',
    'docs/ai/conventions/coding.md': 'docs/ai/conventions/java-conventions.md',
    'docs/ai/conventions/database.md': 'docs/ai/conventions/database-conventions.md',
}
RETIRED_DOCS = ('docs/ai/workflows/development.md', 'docs/ai/tasks/process-template.md')
ENV_PLACEHOLDERS = ('', '××××', '****')


def within(base, target):
    if not target.resolve().is_relative_to(base.resolve()):
        raise ValueError(f'Path escapes intended directory: {target}')
    return target


def safe_relative(value):
    if not isinstance(value, str) or not value or '\\' in value or ':' in value:
        raise ValueError(f'Invalid relative package path: {value}')
    path = PurePosixPath(value)
    if not path.parts or path.is_absolute() or '..' in path.parts or path.as_posix() != value:
        raise ValueError(f'Invalid relative package path: {value}')
    if any(part in ('__pycache__', '.git', 'node_modules') for part in path.parts):
        raise ValueError(f'Runtime/cache must not be bundled: {value}')
    if path.name == '.weknora.env' or path.name.endswith(('.pyc', '.sediment.json', '.update.json')):
        raise ValueError(f'Credentials or runtime ledger must not be bundled: {value}')
    return path


def read_bundle(bundle):
    manifest = json.loads(within(bundle, bundle/'bundle-manifest.json').read_text(encoding='utf-8-sig'))
    declared = manifest.get('skills')
    if (not isinstance(declared, list) or not declared or len(set(declared)) != len(declared)
            or not set(declared).issubset(SKILL_NAMES)):
        raise ValueError('Bundle skills must be a non-empty unique subset of the current capability skills')
    sections = []
    for name in ('files', 'bootstrap_files'):
        rows = manifest.get(name)
        if not isinstance(rows, dict) or not rows:
            raise ValueError(f'Missing {name} integrity inventory; refresh the bundle first')
        verified = {}
        for relative, expected in rows.items():
            parts = safe_relative(relative)
            if (name == 'files') != (parts.parts[0] == 'assets'):
                raise ValueError(f'Path is in the wrong manifest section: {relative}')
            if name == 'bootstrap_files' and not (relative == 'SKILL.md' or parts.parts[0] in ('scripts', 'references', 'tests')):
                raise ValueError(f'Unexpected bootstrap file: {relative}')
            data = within(bundle, bundle.joinpath(*parts.parts)).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f'Bundle integrity mismatch: {relative}')
            verified[relative] = data
        sections.append(verified)
    assets, bootstrap = sections
    required = {'SKILL.md', 'scripts/install_bundle.py', 'scripts/install_mcp.py', 'scripts/refresh_bundle.py', 'scripts/validate_documents.py'}
    if not required.issubset(bootstrap):
        raise ValueError('Missing required verified bootstrap entry')
    actual_bootstrap = {'SKILL.md'} | {p.relative_to(bundle).as_posix()
        for folder, suffix in [('scripts', '.py'), ('references', '.md'), ('tests', '.py')]
        for p in (bundle/folder).rglob('*') if p.is_file() and p.suffix == suffix and '__pycache__' not in p.parts}
    if actual_bootstrap != set(bootstrap):
        raise ValueError('Manifest and bootstrap inventory differ')
    actual = {p.relative_to(bundle).as_posix() for p in (bundle/'assets').rglob('*')
              if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    if actual != set(assets):
        raise ValueError('Manifest and asset inventory differ')
    bundled_skills = {path.split('/')[2] for path in assets if path.startswith('assets/skills/')}
    if not bundled_skills.issubset(set(declared)):
        raise ValueError('Bundle contains undeclared skill assets: ' + ', '.join(sorted(bundled_skills-set(declared))))
    for name in declared:
        if f'assets/skills/{name}/SKILL.md' not in assets:
            raise ValueError(f'Skill entry missing: {name}')
    if any(path.startswith('assets/skills/harness-init/') for path in assets):
        raise ValueError('Recursive harness-init bundling is forbidden')
    validator = document_validator(bundle)
    for baseline in ('generic', 'snapshot'):
        root = bundle/'assets'/('generic-project-docs' if baseline == 'generic' else 'project-docs')
        validation = validator.validate(root, baseline, allow_template_slots=True)
        if validation['errors']:
            raise ValueError(f'Invalid {baseline} document skeleton: ' + json.dumps(validation['errors'], ensure_ascii=True))
    return manifest, assets, bootstrap


def document_validator(bundle):
    spec = importlib.util.spec_from_file_location('harness_document_validator', bundle/'scripts/validate_documents.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def artifact_id(project):
    pom = within(project, project/'pom.xml')
    if not pom.is_file():
        return None
    try:
        tree = ET.fromstring(pom.read_bytes())
        return next((node.text.strip() for node in tree if node.tag.rsplit('}', 1)[-1] == 'artifactId' and node.text), None)
    except ET.ParseError:
        return None


def remote_repo_name(project):
    if not (project/'.git').exists():
        return None
    try:
        result = subprocess.run(['git', '-C', str(project), 'config', '--get', 'remote.origin.url'],
                                capture_output=True, text=True, timeout=5)
        return result.stdout.strip().rstrip('/').rsplit('/', 1)[-1].rsplit(':', 1)[-1].removesuffix('.git') or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def select_baseline(project, manifest, requested):
    if requested != 'auto':
        return requested
    identity = manifest.get('project_identity') or {}
    current_id = artifact_id(project)
    if current_id and current_id == identity.get('maven_artifact_id'):
        return 'snapshot'
    remote = remote_repo_name(project)
    if remote and remote == identity.get('remote_repo_name'):
        return 'snapshot'
    return 'generic'


def skill_data(data, relative, client):
    return data.replace(b'.agents/skills', b'.claude/skills') if client == 'claude' and relative.endswith('.md') else data


def env_values(path):
    values = {}
    if not path.is_file():
        return values
    try:
        text = path.read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError):
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        values[key.strip()] = value.strip()
    return values


def env_configured(path):
    value = env_values(path).get('WEKNORA_API_KEY')
    return bool(value) and value not in ENV_PLACEHOLDERS


def parse_skills(value, manifest):
    available = tuple(manifest['skills'])
    if value in (None, '', 'all'):
        return available
    names = tuple(part.strip() for part in value.split(',') if part.strip())
    if not names or len(set(names)) != len(names) or not set(names).issubset(available):
        raise ValueError('--skills must be a unique comma-separated subset of: ' + ', '.join(available))
    if 'knowledge-sediment' in names and 'weknora-cli' not in names:
        raise ValueError('knowledge-sediment requires weknora-cli in --skills')
    return names


def strip_knowledge_section(data):
    """Remove the mandatory knowledge-sediment entry when that skill is not installed."""
    lines = data.decode('utf-8').splitlines(keepends=True)
    start = next((index for index, line in enumerate(lines) if line.strip() == KNOWLEDGE_HEADING), None)
    if start is None:
        return data
    end = next((index for index in range(start+1, len(lines)) if lines[index].startswith('## ')), len(lines))
    while end < len(lines) and not lines[end].strip():
        end += 1
    lines = lines[:start] + lines[end:]
    startup = next((index for index, line in enumerate(lines) if line.strip() == '## 会话启动技能检查'), None)
    if startup is not None:
        stop = next((index for index in range(startup+1, len(lines)) if lines[index].startswith('## ')), len(lines))
        lines[startup:stop] = ['## 会话启动技能检查\n\n',
                              '本次初始化未选择知识技能，不自动加载或获取知识技能；其余项目内技能按任务需要加载。\n\n']
    return ''.join(lines).replace('\n\n\n', '\n\n').encode('utf-8')


def canonical_doc(relative, baseline, profile="generic"):
    target = LEGACY_DOCS.get(relative)
    if target and baseline == 'generic' and profile == 'generic' and target == 'docs/ai/conventions/java-conventions.md':
        return 'docs/ai/conventions/language-conventions.md'
    return target


def existing_language_conventions(project):
    """Return an existing project-specific conventions filename (e.g. java-conventions.md), if any."""
    conventions = within(project, project/'docs/ai/conventions')
    if not conventions.is_dir():
        return None
    for path in sorted(conventions.glob('*-conventions.md')):
        if path.name not in ('database-conventions.md', 'language-conventions.md'):
            return path.name
    return None


def baseline_documents(assets, baseline, project, client, skills, profile="auto"):
    prefix = 'assets/project-docs/' if baseline == 'snapshot' else 'assets/generic-project-docs/'
    documents = {}
    validator = document_validator(Path(__file__).resolve().parents[1])
    profile = "java" if baseline == "snapshot" else validator.selected_profile(project, profile)
    conventions = validator.profile_conventions(profile) if baseline == "generic" else {}
    profile_language = next((name for name in conventions if name != 'docs/ai/conventions/database-conventions.md'), None)
    language_doc = Path(profile_language).name if profile_language else existing_language_conventions(project) if baseline == 'generic' else None
    for path, data in assets.items():
        if not path.startswith(prefix):
            continue
        relative = path.removeprefix(prefix)
        if relative in conventions:
            data = assets[conventions[relative]]
        if language_doc and relative == 'docs/ai/conventions/language-conventions.md':
            # A project-specific language convention already exists; the generic fallback is redundant.
            continue
        if baseline == 'generic':
            data = data.replace(b'{{PROJECT_NAME}}', project.name.encode('utf-8'))
            if profile == 'java' and relative == 'AGENTS.md':
                reference = assets['assets/project-docs/AGENTS.md']
                start, end = '## 快速导航'.encode(), '## 项目概览'.encode()
                data = data[:data.index(start)] + reference[reference.index(start):reference.index(end)] + data[data.index(end):]
            if language_doc and relative == 'AGENTS.md':
                data = data.replace(b'docs/ai/conventions/language-conventions.md',
                                    f'docs/ai/conventions/{language_doc}'.encode('utf-8'))
        if relative == 'AGENTS.md' and 'knowledge-sediment' not in skills:
            data = strip_knowledge_section(data)
        documents[relative] = skill_data(data, relative, client)
    for relative, source in conventions.items():
        documents[relative] = skill_data(assets[source], relative, client)
    return documents


def required_ignores(project, clients, mode):
    """Return gitignore entries owed by this install.

    `.agents` is ignored exactly once, when the install first creates it. A
    project that already owns the skills root keeps its .gitignore untouched.
    """
    uses_agents = any(CLIENT_ROOTS[selected] == '.agents/skills' for selected in clients)
    if uses_agents:
        if within(project, project/'.agents').exists():
            return []
        return [b'/.agents/'] + (list(IGNORE_LINES) if mode == 'full' else [])
    return list(IGNORE_LINES) if mode == 'full' else []


def make_plan(project, client, manifest, assets, bootstrap, mode, baseline, skills=(),
              overwrite=False, manifest_bytes=None, profile="auto"):
    clients = list(BOTH_CLIENTS) if client == 'both' else [client]
    rows = []
    if mode == 'full':
        docs = baseline_documents(assets, baseline, project, client, skills, profile)
        if not docs:
            raise ValueError(f'No {baseline} project baseline in this bundle')
        for relative, data in docs.items():
            rows.append({'path': relative, 'data': data, 'kind': 'document', 'group': None})
    for selected in clients:
        root = CLIENT_ROOTS[selected]
        for path, data in assets.items():
            if path.startswith('assets/skills/'):
                name = path.split('/')[2]
                if name not in skills:
                    continue
                relative = path.removeprefix('assets/skills/')
                rows.append({'path': root+'/'+relative, 'data': skill_data(data, relative, selected), 'kind': 'skill', 'group': selected+'/'+relative.split('/')[0]})
        if 'weknora-cli' in skills:
            template = (assets.get('assets/skills/weknora-cli/.weknora.env.example')
                        or assets.get('assets/skills/weknora-cli/templates/weknora.env.example'))
            if template is not None:
                rows.append({'path': root+'/weknora-cli/.weknora.env', 'data': template, 'kind': 'config', 'group': None})
        kit = {**assets, **bootstrap, 'bundle-manifest.json': manifest_bytes if manifest_bytes is not None else (json.dumps(manifest, ensure_ascii=False, indent=2)+'\n').encode('utf-8')}
        for path, data in kit.items():
            rows.append({'path': root+'/harness-init/'+path, 'data': data, 'kind': 'bootstrap', 'group': selected+'/harness-init'})
    ignore = within(project, project/'.gitignore')
    original = ignore.read_bytes() if ignore.is_file() else b''
    newline = b'\r\n' if b'\r\n' in original else b'\n'
    existing = {line.strip() for line in original.splitlines()}
    missing = [line for line in required_ignores(project, clients, mode) if line not in existing]
    if missing:
        data = original + (b'' if not original or original.endswith(b'\n') else newline) + newline.join(missing)+newline
        rows.append({'path': '.gitignore', 'data': data, 'kind': 'ignore', 'group': None})
    seen, blocked = set(), set()
    for row in rows:
        if row['path'] in seen:
            raise ValueError('Duplicate destination: '+row['path'])
        seen.add(row['path'])
        target = within(project, project/row['path'])
        if target.exists() and not target.is_file():
            raise ValueError(f'Destination is not a regular file: {target}')
        existing = target.read_bytes() if target.exists() else None
        if existing == row['data']:
            row['action'] = 'identical'
        elif existing is None:
            row['action'] = 'create'
        elif row['kind'] == 'ignore' or (row['group'] and overwrite):
            row['action'] = 'update'
        else:
            row['action'] = 'preserve'
            if row['group']:
                blocked.add(row['group'])
    for row in rows:
        if row['group'] in blocked and row['action'] != 'identical':
            row['action'] = 'preserve' if (project/row['path']).exists() else 'skip_existing_version'
    return rows, sorted(blocked)


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name+'.harness-'+uuid.uuid4().hex+'.tmp')
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def obsolete_bootstrap_assets(project, rows, client, overwrite):
    if not overwrite:
        return []
    clients = list(BOTH_CLIENTS) if client == 'both' else [client]
    obsolete = []
    for selected in clients:
        kit = within(project, project/CLIENT_ROOTS[selected]/'harness-init')
        old_manifest = within(project, kit/'bundle-manifest.json')
        if not old_manifest.is_file():
            continue
        old = json.loads(old_manifest.read_text(encoding='utf-8-sig'))
        old_assets = {path for path in old.get('files', {}) if safe_relative(path).parts[0] == 'assets'}
        planned = {row['path'] for row in rows}
        for path in (kit/'assets').rglob('*'):
            if not path.is_file() or '__pycache__' in path.parts or path.suffix == '.pyc':
                continue
            within(project, path)
            relative, destination = path.relative_to(kit).as_posix(), path.relative_to(project).as_posix()
            if destination not in planned:
                if relative not in old_assets:
                    raise ValueError(f'Unmanaged old bundle asset requires manual reconciliation: {destination}')
                obsolete.append(destination)
    return obsolete


def run_local_entry(command, project):
    try:
        run = subprocess.run(command, cwd=project, capture_output=True, text=True,
                             encoding='utf-8', errors='replace', timeout=20,
                             env={**os.environ, 'PYTHONUTF8': '1'})
        return {'exitCode': run.returncode, 'ready': run.returncode == 0}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {'ready': False, 'error': type(error).__name__}


def inspect_project(project, assets, baseline, skills, client, mode="full", profile="auto"):
    """Read-only report of missing, conflicting, legacy and retired Harness entries."""
    issues = []
    clients = list(BOTH_CLIENTS) if client == 'both' else [client]
    planned = baseline_documents(assets, baseline, project, client, skills, profile) if mode == "full" else {}
    for relative, data in planned.items():
        target = within(project, project/relative)
        if not target.is_file():
            issues.append({'code': 'missing_document', 'severity': 'info', 'path': relative, 'action': 'create'})
        elif target.read_bytes() != data:
            issues.append({'code': 'document_conflict', 'severity': 'warning', 'path': relative,
                           'action': 'preserve_manual_review'})
    ignore = within(project, project/'.gitignore')
    existing = {line.strip() for line in (ignore.read_bytes().splitlines() if ignore.is_file() else [])}
    for line in required_ignores(project, clients, mode):
        if line not in existing:
            issues.append({'code': 'missing_ignore', 'severity': 'info', 'path': '.gitignore',
                           'value': line.decode('utf-8'), 'action': 'append'})
    for relative in (LEGACY_DOCS if mode == "full" else ()):
        if within(project, project/relative).is_file():
            canonical = canonical_doc(relative, baseline, profile)
            issues.append({'code': 'legacy_document', 'severity': 'warning', 'path': relative,
                           'canonical': canonical, 'action': 'archive_to_backup'})
    for relative in (RETIRED_DOCS if mode == "full" else ()):
        if within(project, project/relative).is_file():
            issues.append({'code': 'retired_document', 'severity': 'warning', 'path': relative,
                           'action': 'archive_to_backup'})
    for selected in clients:
        root = CLIENT_ROOTS[selected]
        for path, data in assets.items():
            if not path.startswith('assets/skills/'):
                continue
            name = path.split('/')[2]
            if name not in skills:
                continue
            relative = path.removeprefix('assets/skills/')
            destination = (Path(root)/relative).as_posix()
            target = within(project, project/destination)
            if not target.is_file():
                issues.append({'code': 'missing_skill_file', 'severity': 'info', 'path': destination,
                               'action': 'create'})
            elif target.read_bytes() != skill_data(data, relative, selected):
                issues.append({'code': 'skill_version_conflict', 'severity': 'warning', 'path': destination,
                               'action': 'preserve'})
    if 'weknora-cli' in skills:
        for selected in clients:
            relative = (Path(CLIENT_ROOTS[selected])/'weknora-cli/.weknora.env').as_posix()
            config_path = within(project, project/relative)
            if not config_path.is_file():
                issues.append({'code': 'missing_weknora_config', 'severity': 'info', 'path': relative,
                               'action': 'create_from_template'})
            elif not env_configured(config_path):
                issues.append({'code': 'weknora_placeholders', 'severity': 'info', 'path': relative,
                               'action': 'fill_placeholders'})
    return issues


def legacy_targets(project, baseline, profile="generic"):
    targets = []
    for relative in (*LEGACY_DOCS, *RETIRED_DOCS):
        path = within(project, project/relative)
        if path.is_file():
            targets.append((relative, canonical_doc(relative, baseline, profile)))
    return targets


def knowledge_readiness(project, client, dry_run, skills):
    selected = 'project' if client == 'both' else client
    base = within(project, project/CLIENT_ROOTS[selected])
    chosen = [name for name in skills if name in KNOWLEDGE_SKILLS]
    result = {'localReady': False, 'remoteStatus': 'not_verified', 'selectedSkills': chosen,
              'configurationFile': str(base/'weknora-cli/.weknora.env'),
              'credentialPolicy': 'No credentials are copied or overwritten.',
              'verifyCommand': [sys.executable, str(base/'weknora-cli/weknora.py'), 'selftest'] if 'weknora-cli' in chosen else None}
    if not chosen:
        return {**result, 'localReady': True, 'status': 'not_selected',
                'message': 'Knowledge skills were not selected; no bridge is installed or verified.'}
    if dry_run:
        return {**result, 'status': 'planned'}
    required = []
    if 'knowledge-sediment' in chosen:
        required += ['knowledge-sediment/SKILL.md', 'knowledge-sediment/sediment.py', 'knowledge-sediment/config.json']
    if 'weknora-cli' in chosen:
        required += ['weknora-cli/SKILL.md', 'weknora-cli/weknora.py']
    missing = [name for name in required if not within(project, base/name).is_file()]
    if missing:
        return {**result, 'status': 'incomplete', 'missing': missing}
    if 'knowledge-sediment' in chosen:
        config = json.loads((base/'knowledge-sediment/config.json').read_text(encoding='utf-8-sig'))
        for item in config.get('document_types', {}).values():
            template = within(base/'knowledge-sediment', base/'knowledge-sediment'/item['template'])
            if not template.is_file():
                raise ValueError('Knowledge template is missing: '+str(template))
    probes = {}
    if 'knowledge-sediment' in chosen:
        probes['knowledge-sediment/sediment.py'] = run_local_entry(
            [sys.executable, '-B', str(base/'knowledge-sediment/sediment.py'), '--help'], project)
    if 'weknora-cli' in chosen:
        probes['weknora-cli/weknora.py'] = run_local_entry(
            [sys.executable, '-B', str(base/'weknora-cli/weknora.py'), '--help'], project)
    config_path = within(project, base/'weknora-cli/.weknora.env')
    if 'weknora-cli' in chosen:
        present = config_path.is_file()
        configured = env_configured(config_path) if present else False
        action = 'review_existing' if configured else 'fill_placeholders' if present else 'create_from_template'
    else:
        present, configured, action = False, False, 'not_selected'
    ready = bool(probes) and all(probe['ready'] for probe in probes.values())
    return {**result, 'localReady': ready, 'status': 'local_ready' if ready else 'failed',
            'configurationPresent': present, 'configurationConfigured': configured,
            'configurationAction': action, 'probes': probes}


def install(args, bundle=None):
    bundle = Path(bundle or Path(__file__).resolve().parent.parent).resolve()
    project = Path(args.project_root).expanduser().resolve()
    if project.exists() and not project.is_dir():
        raise ValueError('Project root must be a directory')
    manifest, assets, bootstrap = read_bundle(bundle)
    skills = parse_skills(getattr(args, 'skills', 'all'), manifest)
    check = bool(getattr(args, 'check', False))
    normalize = bool(getattr(args, 'normalize', False))
    if check and normalize:
        raise ValueError('--check and --normalize cannot be combined')
    baseline = select_baseline(project, manifest, args.baseline)
    profile = 'java' if baseline == 'snapshot' else document_validator(bundle).selected_profile(project, getattr(args, 'profile', 'auto'))
    if check:
        if not project.is_dir():
            raise ValueError('Project root must be an existing directory for --check')
        issues = inspect_project(project, assets, baseline, skills, args.client, args.mode, profile)
        if args.mode == 'full':
            for error in document_validator(bundle).validate(project, baseline, skills, profile=profile, client=args.client)['errors']:
                issues.append({'code': 'document_structure', 'severity': 'warning', 'path': error['file'],
                               'detail': error, 'action': 'preserve_manual_review'})
        plan, _ = make_plan(project, args.client, manifest, assets, bootstrap, args.mode, baseline, skills,
                            manifest_bytes=(bundle/'bundle-manifest.json').read_bytes(), profile=profile)
        for row in plan:
            if row['kind'] == 'bootstrap' and row['action'] != 'identical':
                issues.append({'code': 'bootstrap_' + row['action'], 'severity': 'warning', 'path': row['path'],
                               'action': 'preserve_manual_review' if row['action'] == 'preserve' else 'install_missing_version'})
        mcp_inspection = {'status': 'skipped'}
        if args.mcp != 'skip':
            spec = importlib.util.spec_from_file_location('harness_check_mcp', bundle/'scripts/install_mcp.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            mcp_inspection, _ = module.install(argparse.Namespace(project_root=str(project), client=args.client,
                mode=args.mode, dry_run=True, detect_only=True, timeout=args.timeout, manage_ignore=False), bundle=bundle)
            if mcp_inspection['status'] in ('missing', 'failed', 'blocked'):
                issues.append({'code': 'mcp_' + mcp_inspection['status'], 'severity': 'warning',
                               'path': '.mcp.json' if args.client in ('project', 'claude') else '.codex/config.toml',
                               'action': 'inspect_project_configuration'})
        return {'bundleVersion': manifest['version'], 'project': str(project), 'mode': args.mode,
                'client': args.client, 'baseline': baseline, 'conventionProfile': profile, 'skills': [*skills, 'harness-init'],
                'writes': False, 'issues': issues, 'mcpInspection': mcp_inspection,
                'status': 'issues_found' if issues else 'clean',
                'message': 'Read-only check. Nothing was written.'}, 0
    if normalize and args.mode != 'full':
        raise ValueError('--normalize requires --mode full')
    rows, preserved = make_plan(project, args.client, manifest, assets, bootstrap, args.mode, baseline, skills,
                                args.overwrite_skills, (bundle/'bundle-manifest.json').read_bytes(), profile=profile)
    obsolete = obsolete_bootstrap_assets(project, rows, args.client, args.overwrite_skills)
    legacy = legacy_targets(project, baseline, profile) if normalize and project.is_dir() else []
    result = {'bundleVersion': manifest['version'], 'project': str(project), 'mode': args.mode,
              'client': args.client, 'baseline': baseline, 'conventionProfile': profile, 'dryRun': args.dry_run,
              'skills': [*skills, 'harness-init'], 'preservedSkillVersions': preserved,
              'files': [{k: v for k, v in row.items() if k != 'data'} for row in rows], 'archivedOldAssets': obsolete,
              'normalized': [{'path': relative, 'canonical': canonical, 'archived': None} for relative, canonical in legacy],
              'stages': []}
    backup_root = within(project, project/'.harness/backups'/('init-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]))
    if not args.dry_run:
        project.mkdir(parents=True, exist_ok=True)
        for relative in obsolete:
            source, target = within(project, project/relative), within(project, backup_root/'obsolete'/relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
        for entry in result['normalized']:
            source = within(project, project/entry['path'])
            if not source.is_file():
                continue
            target = within(project, backup_root/'legacy'/entry['path'])
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
            entry['archived'] = str(target.relative_to(project))
        for row in rows:
            if row['action'] not in ('create', 'update'):
                continue
            target = within(project, project/row['path'])
            if row['action'] == 'update':
                backup = within(project, backup_root/row['path'])
                atomic_write(backup, target.read_bytes())
                result.setdefault('backups', []).append(str(backup.relative_to(project)))
            atomic_write(target, row['data'])
    preserved_documents = [row['path'] for row in rows if row['kind'] == 'document' and row['action'] in ('preserve', 'skip_existing_version')]
    result['preservedDocuments'] = preserved_documents
    result['stages'].append({'id': 'project_harness', 'status': 'skipped' if args.mode == 'skills' else 'planned' if args.dry_run else 'prepared',
                             'facts': 'snapshot' if baseline == 'snapshot' else 'scan_target_project_before_claiming_architecture_complete'})
    mcp_result, mcp_code = {'status': 'skipped'}, 0
    if args.mcp != 'skip':
        spec = importlib.util.spec_from_file_location('harness_install_mcp', bundle/'scripts/install_mcp.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        mcp_args = argparse.Namespace(project_root=str(project), client=args.client, mode=args.mode,
                                      dry_run=args.dry_run, timeout=args.timeout, detect_only=args.mcp == 'detect', manage_ignore=False)
        mcp_result, mcp_code = module.install(mcp_args, bundle=bundle)
    result['stages'].append({'id': 'skills_and_mcp', 'skillsStatus': 'planned' if args.dry_run else 'partial' if preserved else 'installed', 'mcp': mcp_result})
    knowledge = knowledge_readiness(project, args.client, args.dry_run, skills)
    knowledge_ok = knowledge['status'] in ('local_ready', 'not_selected') or (args.dry_run and knowledge['status'] == 'planned')
    result['stages'].append({'id': 'knowledge_bridge', **knowledge})
    validation = ({'status': 'skipped', 'errors': []} if args.mode == 'skills' else
                  {'status': 'planned', 'errors': []} if args.dry_run else
                  document_validator(bundle).validate(project, baseline, skills, profile=profile, client=args.client))
    result['documentValidation'] = validation
    result['contentReview'] = 'not_applicable' if args.mode == 'skills' else 'required'
    documents_ok = validation['status'] in ('passed', 'skipped', 'planned')
    result['stages'].append({'id': 'verification', 'status': 'planned' if args.dry_run else 'incomplete' if mcp_code or not knowledge_ok or preserved or not documents_ok else 'local_checks_complete',
                             'clientReloadRequired': args.mcp != 'skip', 'remoteKnowledgeVerified': False})
    result['status'] = ('planned' if args.dry_run else 'blocked' if mcp_result.get('status') == 'blocked' else 'failed' if mcp_code or not knowledge_ok
                        else 'partial' if preserved or preserved_documents or not documents_ok else 'installed')
    result['message'] = 'Existing documents and different skill versions are preserved; preserved documents are reported instead of claimed as normalized. File installation is not completed project adaptation: documentValidation and contentReview must be reviewed separately. Local readiness is separate from remote connectivity and client reload.'
    return result, 3 if result['status'] == 'blocked' else 2 if result['status'] == 'failed' else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', required=True)
    parser.add_argument('--client', choices=('project', 'codex', 'claude', 'both'), default='project',
                        help='project installs into the current project .agents/skills (default); other values are optional client-specific layouts')
    parser.add_argument('--mode', choices=('full', 'skills'), default='full')
    parser.add_argument('--baseline', choices=('auto', 'snapshot', 'generic'), default='auto')
    parser.add_argument('--profile', default='auto', help='auto, generic, or a registered convention profile')
    parser.add_argument('--mcp', choices=('auto', 'detect', 'skip'), default='auto')
    parser.add_argument('--skills', default='all',
                        help='all or a comma-separated subset of development-workflow,knowledge-sediment,weknora-cli')
    parser.add_argument('--check', action='store_true', help='read-only report of missing, conflicting, legacy and retired entries')
    parser.add_argument('--normalize', action='store_true', help='archive known legacy/retired documents to .harness/backups, then install')
    parser.add_argument('--timeout', type=int, default=180)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--overwrite-skills', action='store_true')
    args = parser.parse_args()
    try:
        result, code = install(args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        result, code = {'status': 'error', 'error': str(error)}, 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
