import json
import os
import random
import re
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache

try:
    import fcntl
    HAS_FCNTL = True
except ImportError:
    HAS_FCNTL = False

try:
    import msvcrt
    HAS_MSVCRT = True
except ImportError:
    HAS_MSVCRT = False


CONFIG_FILENAME = 'experiment_config.json'
ASSIGNMENT_FILENAME = 'subject_assignments.json'
TAG_PATTERN = re.compile(r'<\|([a-zA-Z0-9_]+)\|>')


def get_experiment_root(experiment_name):
    from flask import current_app

    return os.path.join(current_app.config['EXPERIMENTS_DIR'], experiment_name)


def _load_json(path):
    with open(path, 'r', encoding='utf-8') as handle:
        return json.load(handle)


@lru_cache(maxsize=32)
def get_subject_pool_config(experiment_name):
    from flask import current_app

    config_path = os.path.join(current_app.config['EXPERIMENTS_DIR'], experiment_name, CONFIG_FILENAME)
    if not os.path.exists(config_path):
        return None

    config = _load_json(config_path)
    root = os.path.dirname(config_path)

    for key in ('subject_manifest_dir', 'data_root', 'translation_jsonl'):
        config[f'{key}_abs'] = os.path.abspath(os.path.join(root, config[key]))

    config['experiment_root_abs'] = os.path.abspath(root)
    return config


def uses_subject_pool(experiment_name):
    return get_subject_pool_config(experiment_name) is not None


def iter_subject_pool_experiments():
    from flask import current_app

    experiments_dir = current_app.config['EXPERIMENTS_DIR']
    if not os.path.exists(experiments_dir):
        return []

    experiments = []
    for item in os.listdir(experiments_dir):
        experiment_path = os.path.join(experiments_dir, item)
        if os.path.isdir(experiment_path) and os.path.exists(os.path.join(experiment_path, CONFIG_FILENAME)):
            experiments.append(item)
    return sorted(experiments)


def _require_fields(record, fields, source):
    missing = [field for field in fields if field not in record or record[field] in (None, '')]
    if missing:
        raise ValueError(f'{source} missing required fields: {", ".join(missing)}')


def _sorted_subject_ids(config):
    manifest_dir = config['subject_manifest_dir_abs']
    subject_ids = []
    for name in os.listdir(manifest_dir):
        if name.startswith('sub') and name.endswith('.jsonl'):
            subject_ids.append(name[:-6])
    return sorted(subject_ids)


def _subject_manifest_path(config, subject_id):
    return os.path.join(config['subject_manifest_dir_abs'], f'{subject_id}.jsonl')


def normalize_audio_path(experiment_name, raw_audio_path):
    config = get_subject_pool_config(experiment_name)
    if not config:
        return raw_audio_path

    data_root = config['data_root_abs']
    normalized_input = str(raw_audio_path).replace('\\', '/')
    dataset_name = os.path.basename(os.path.dirname(data_root))
    marker = f'/{dataset_name}/data/'
    if marker in normalized_input:
        relative_path = normalized_input.split(marker, 1)[1]
        candidate = os.path.abspath(os.path.join(data_root, relative_path))
        if not candidate.startswith(data_root):
            raise ValueError(f'Audio path is outside configured data_root: {raw_audio_path}')
        return relative_path.replace('\\', '/')

    source_abs = os.path.abspath(raw_audio_path)
    if not source_abs.startswith(data_root):
        raise ValueError(f'Audio path is outside configured data_root: {raw_audio_path}')

    relative_path = os.path.relpath(source_abs, data_root)
    return relative_path.replace('\\', '/')


def resolve_subject_pool_asset_path(experiment_name, relative_path):
    config = get_subject_pool_config(experiment_name)
    if not config:
        return None

    candidate = os.path.abspath(os.path.join(config['data_root_abs'], relative_path))
    if not candidate.startswith(config['data_root_abs']):
        raise ValueError(f'Asset path escapes data_root: {relative_path}')
    return candidate


def _load_translation_map(config):
    translation_map = {}
    with open(config['translation_jsonl_abs'], 'r', encoding='utf-8') as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                payload = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f'translation_jsonl invalid at line {line_number}: {exc.msg}'
                ) from exc

            _require_fields(payload, ('audio_id', 'content'), f'translation_jsonl line {line_number}')
            translation_map[payload['audio_id']] = payload['content']
    return translation_map


@lru_cache(maxsize=32)
def get_translation_map(experiment_name):
    config = get_subject_pool_config(experiment_name)
    if not config:
        return {}
    return _load_translation_map(config)


def _load_subject_rows(config, subject_id):
    path = _subject_manifest_path(config, subject_id)
    rows = []
    with open(path, 'r', encoding='utf-8') as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                payload = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f'{subject_id} invalid JSON at line {line_number}: {exc.msg}'
                ) from exc

            _require_fields(
                payload,
                ('subject_id', 'system', 'category', 'audio_id', 'content', 'audio_path'),
                f'{subject_id} line {line_number}'
            )
            rows.append(payload)
    return rows


def validate_subject_pool_experiment(experiment_name):
    config = get_subject_pool_config(experiment_name)
    if not config:
        return None

    errors = []

    for key in ('subject_manifest_dir_abs', 'data_root_abs', 'translation_jsonl_abs'):
        if not os.path.exists(config[key]):
            errors.append(f'{experiment_name}: missing configured path {config[key]}')

    if errors:
        raise RuntimeError('\n'.join(errors))

    subject_ids = _sorted_subject_ids(config)
    if not subject_ids:
        raise RuntimeError(f'{experiment_name}: no subject manifests found')

    expected_subjects = config.get('expected_subjects')
    if expected_subjects and len(subject_ids) != expected_subjects:
        errors.append(f'{experiment_name}: expected {expected_subjects} subject manifests, found {len(subject_ids)}')

    get_translation_map.cache_clear()
    translation_map = get_translation_map(experiment_name)
    if not translation_map:
        errors.append(f'{experiment_name}: translation file is empty')

    expected_systems = set(config['systems'])

    for subject_id in subject_ids:
        try:
            rows = _load_subject_rows(config, subject_id)
        except ValueError as exc:
            errors.append(f'{experiment_name}: {exc}')
            continue

        expected_rows = config.get('expected_rows_per_subject')
        if expected_rows and len(rows) != expected_rows:
            errors.append(f'{experiment_name}: {subject_id} should contain {expected_rows} rows, found {len(rows)}')
            continue

        grouped = {}
        for row in rows:
            if row['subject_id'] != subject_id:
                errors.append(f'{experiment_name}: {subject_id} contains mismatched subject_id {row["subject_id"]}')
            relative_audio_path = normalize_audio_path(experiment_name, row['audio_path'])
            asset_path = resolve_subject_pool_asset_path(experiment_name, relative_audio_path)
            if not os.path.exists(asset_path):
                errors.append(f'{experiment_name}: missing audio file {asset_path}')

            group = grouped.setdefault(
                row['audio_id'],
                {
                    'category': row['category'],
                    'content': row['content'],
                    'systems': set()
                }
            )
            if group['category'] != row['category']:
                errors.append(f'{experiment_name}: {subject_id}/{row["audio_id"]} has inconsistent category')
            if group['content'] != row['content']:
                errors.append(f'{experiment_name}: {subject_id}/{row["audio_id"]} has inconsistent content')
            group['systems'].add(row['system'])

        expected_groups = config.get('expected_groups_per_subject')
        if expected_groups and len(grouped) != expected_groups:
            errors.append(f'{experiment_name}: {subject_id} should contain {expected_groups} audio groups, found {len(grouped)}')

        for audio_id, payload in grouped.items():
            if payload['systems'] != expected_systems:
                errors.append(
                    f'{experiment_name}: {subject_id}/{audio_id} systems mismatch: '
                    f'expected {sorted(expected_systems)}, found {sorted(payload["systems"])}'
                )

    if errors:
        raise RuntimeError('\n'.join(errors))

    return {
        'subject_ids': subject_ids,
        'translation_count': len(translation_map)
    }


def validate_all_subject_pool_experiments():
    reports = {}
    for experiment_name in iter_subject_pool_experiments():
        try:
            reports[experiment_name] = validate_subject_pool_experiment(experiment_name)
        except RuntimeError as exc:
            print(f"WARNING: Validation failed for {experiment_name}: {exc}")
            reports[experiment_name] = {'error': str(exc)}
    return reports


def validate_subject_id(experiment_name, subject_id):
    """Check if a subject_id corresponds to a valid manifest file."""
    config = get_subject_pool_config(experiment_name)
    if not config:
        return False
    manifest_path = _subject_manifest_path(config, subject_id)
    return os.path.exists(manifest_path)


def get_all_subject_ids(experiment_name):
    """Return all valid subject IDs for a subject-pool experiment."""
    config = get_subject_pool_config(experiment_name)
    if not config:
        return []
    return _sorted_subject_ids(config)


def _assignment_state_path(experiment_name):
    experiment_root = get_experiment_root(experiment_name)
    results_dir = os.path.join(experiment_root, 'results')
    os.makedirs(results_dir, exist_ok=True)
    return os.path.join(results_dir, ASSIGNMENT_FILENAME)


def _lock_file(handle):
    if HAS_FCNTL:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        return
    if HAS_MSVCRT:
        handle.seek(0)
        if handle.tell() == 0:
            handle.write('0')
            handle.flush()
            handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)


def _unlock_file(handle):
    if HAS_FCNTL:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return
    if HAS_MSVCRT:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


@contextmanager
def locked_assignment_state(experiment_name):
    state_path = _assignment_state_path(experiment_name)
    lock_path = f'{state_path}.lock'
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)

    with open(lock_path, 'a+', encoding='utf-8') as lock_handle:
        _lock_file(lock_handle)
        try:
            if os.path.exists(state_path):
                with open(state_path, 'r', encoding='utf-8') as state_handle:
                    state = json.load(state_handle)
            else:
                state = {'subjects': {}, 'users': {}}

            yield state

            temp_path = f'{state_path}.tmp'
            with open(temp_path, 'w', encoding='utf-8') as state_handle:
                json.dump(state, state_handle, ensure_ascii=False, indent=2)
            os.replace(temp_path, state_path)
        finally:
            _unlock_file(lock_handle)


def assign_subject_id(experiment_name, user_id):
    config = get_subject_pool_config(experiment_name)
    if not config:
        return None

    subject_ids = _sorted_subject_ids(config)
    timestamp = datetime.utcnow().isoformat()

    with locked_assignment_state(experiment_name) as state:
        existing = state['users'].get(user_id)
        if existing and existing.get('status') == 'assigned':
            return existing.get('subject_id')

        subjects = state.setdefault('subjects', {})
        users = state.setdefault('users', {})

        available = [
            subject_id for subject_id in subject_ids
            if subject_id not in subjects
        ]
        if available:
            chosen_subject = available[0]
        else:
            incomplete = []
            for subject_id in subject_ids:
                payload = subjects.get(subject_id, {})
                if payload.get('status') != 'completed':
                    incomplete.append(
                        (
                            payload.get('last_assigned_at', ''),
                            subject_id
                        )
                    )

            if not incomplete:
                raise RuntimeError(f'No allocatable subject_ids remain for {experiment_name}')

            incomplete.sort()
            chosen_subject = incomplete[0][1]

        subject_state = subjects.setdefault(chosen_subject, {})
        subject_state['status'] = 'assigned'
        subject_state['assigned_user_id'] = user_id
        subject_state['assigned_at'] = subject_state.get('assigned_at') or timestamp
        subject_state['last_assigned_at'] = timestamp
        subject_state['assignment_count'] = int(subject_state.get('assignment_count', 0)) + 1

        users[user_id] = {
            'subject_id': chosen_subject,
            'status': 'assigned',
            'assigned_at': timestamp
        }

        return chosen_subject


def mark_subject_completed(experiment_name, user_id, subject_id):
    if not uses_subject_pool(experiment_name):
        return True

    timestamp = datetime.utcnow().isoformat()
    with locked_assignment_state(experiment_name) as state:
        subjects = state.setdefault('subjects', {})
        users = state.setdefault('users', {})

        subject_state = subjects.setdefault(subject_id, {})
        subject_state['status'] = 'completed'
        subject_state['completed_at'] = timestamp
        subject_state['completed_user_id'] = user_id

        if user_id in users:
            users[user_id]['status'] = 'completed'
            users[user_id]['completed_at'] = timestamp

    return True


def parse_tagged_content(content, experiment_name):
    config = get_subject_pool_config(experiment_name) or {}
    definitions = config.get('tag_definitions', {})
    matches = list(TAG_PATTERN.finditer(content or ''))
    sections = []

    if not matches:
        return sections

    for index, match in enumerate(matches):
        tag_key = match.group(1)
        value_start = match.end()
        value_end = matches[index + 1].start() if index + 1 < len(matches) else len(content)
        value = content[value_start:value_end].strip()
        definition = definitions.get(tag_key, {})
        sections.append(
            {
                'key': tag_key,
                'token': match.group(0),
                'value': value,
                'label_en': definition.get('label_en', tag_key.upper()),
                'label_zh': definition.get('label_zh', tag_key.upper()),
                'description_en': definition.get('description_en', ''),
                'description_zh': definition.get('description_zh', '')
            }
        )

    return sections


def get_tag_definitions(experiment_name):
    config = get_subject_pool_config(experiment_name)
    if not config:
        return []

    definitions = []
    for key, payload in config.get('tag_definitions', {}).items():
        definitions.append(
            {
                'key': key,
                'token': f'<|{key}|>',
                'label_en': payload.get('label_en', key.upper()),
                'label_zh': payload.get('label_zh', key.upper()),
                'description_en': payload.get('description_en', ''),
                'description_zh': payload.get('description_zh', '')
            }
        )
    return definitions


def get_subject_pool_welcome_sections(experiment_name):
    config = get_subject_pool_config(experiment_name)
    if not config:
        return []
    return config.get('welcome_sections', [])


def build_subject_pool_questions(experiment_name, user_id=None, subject_id=None):
    config = get_subject_pool_config(experiment_name)
    if not config:
        return []

    chosen_subject = subject_id or (assign_subject_id(experiment_name, user_id) if user_id else _sorted_subject_ids(config)[0])
    rows = _load_subject_rows(config, chosen_subject)
    translation_map = get_translation_map(experiment_name)

    groups = {}
    for row in rows:
        relative_audio_path = normalize_audio_path(experiment_name, row['audio_path'])
        payload = groups.setdefault(
            row['audio_id'],
            {
                'sample_id': row['audio_id'],
                'audio_id': row['audio_id'],
                'subject_id': chosen_subject,
                'task_type': config.get('task_type', 'mecat'),
                'category': row['category'],
                'metrics': list(config['metrics']),
                'content': row['content'],
                'translated_content': translation_map.get(row['audio_id'], row['content']),
                'show_prompt': False,
                'show_gt_audio': False,
                'show_gt_audio_mel': False,
                'show_prompt_mel': False,
                'show_gen_audio_mel': False,
                'ui_mode': 'mecat_subject_pool',
                'systems': []
            }
        )
        payload['systems'].append(
            {
                'system_id': row['system'],
                'system_name': row['system'],
                'original_system_name': row['system'],
                'audio_path': relative_audio_path
            }
        )

    questions = list(groups.values())
    randomizer = random.Random(f'{user_id or "preview"}::{chosen_subject}')
    randomizer.shuffle(questions)

    for question in questions:
        system_randomizer = random.Random(f'{user_id or "preview"}::{chosen_subject}::{question["audio_id"]}')
        system_randomizer.shuffle(question['systems'])
        for index, system in enumerate(question['systems'], start=1):
            system['system_name'] = f'Sample {index}'

    return questions
