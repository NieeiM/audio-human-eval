import os
import json
import random
from contextlib import contextmanager
from datetime import datetime
from flask import current_app
from app.main.subject_pool import (
    _lock_file,
    _unlock_file,
    build_subject_pool_questions,
    get_subject_pool_config,
    get_subject_pool_welcome_sections,
    mark_subject_completed,
    uses_subject_pool,
    validate_subject_id
)

try:
    import fcntl
    HAS_FCNTL = True
except ImportError:
    HAS_FCNTL = False

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False


def get_available_experiments():
    experiments_dir = current_app.config['EXPERIMENTS_DIR']
    experiments = []

    if os.path.exists(experiments_dir):
        for item in os.listdir(experiments_dir):
            experiment_path = os.path.join(experiments_dir, item)
            if os.path.isdir(experiment_path):
                manifest_yaml = os.path.join(experiment_path, 'manifest.yaml')
                manifest_jsonl = os.path.join(experiment_path, 'manifest.jsonl')
                metric_path = os.path.join(experiment_path, 'metric_definition.json')
                advanced_config = os.path.join(experiment_path, 'experiment_config.json')

                manifest_exists = os.path.exists(manifest_yaml) or os.path.exists(manifest_jsonl)

                if (manifest_exists or os.path.exists(advanced_config)) and os.path.exists(metric_path):
                    experiments.append(item)

    return sorted(experiments)


def get_experiment_metadata(experiment_name):
    config = get_subject_pool_config(experiment_name)
    if not config:
        return {
            'display_name': experiment_name,
            'welcome_sections': [],
            'is_subject_pool': False,
            'verification_title': None
        }

    return {
        'display_name': config.get('display_name', experiment_name),
        'welcome_sections': get_subject_pool_welcome_sections(experiment_name),
        'is_subject_pool': True,
        'verification_title': config.get('verification_title'),
        'tag_definitions': config.get('tag_definitions', {})
    }


def load_questions(experiment_name, user_id=None):
    if uses_subject_pool(experiment_name):
        return build_subject_pool_questions(experiment_name, user_id=user_id, subject_id=user_id)

    experiment_path = os.path.join(current_app.config['EXPERIMENTS_DIR'], experiment_name)
    manifest_yaml = os.path.join(experiment_path, 'manifest.yaml')
    manifest_jsonl = os.path.join(experiment_path, 'manifest.jsonl')

    questions = []

    if os.path.exists(manifest_yaml) and HAS_YAML:
        try:
            with open(manifest_yaml, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)
                if data and 'samples' in data:
                    questions = data['samples']
                else:
                    current_app.logger.error("Invalid YAML format: missing 'samples' key")
                    return []
        except Exception as e:
            current_app.logger.error(f"Error loading YAML manifest: {e}")
            return []

    elif os.path.exists(manifest_jsonl):
        try:
            with open(manifest_jsonl, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.strip():
                        question = json.loads(line)
                        questions.append(question)
        except Exception as e:
            current_app.logger.error(f"Error loading JSONL manifest: {e}")
            return []

    else:
        current_app.logger.error(f"No manifest file found for experiment {experiment_name}")
        return []

    processed_questions = []
    for question in questions:
        if 'systems' in question:
            systems = question['systems'].copy()

            if user_id:
                seed_value = hash(user_id + str(question.get('sample_id', '')))
                random.seed(seed_value)

            random.shuffle(systems)
            for i, system in enumerate(systems):
                system['system_name'] = f"Sample {i+1}"
            question['systems'] = systems

            if user_id:
                random.seed()

        processed_questions.append(question)

    return processed_questions


def load_metric_definitions(experiment_name):
    metric_path = os.path.join(current_app.config['EXPERIMENTS_DIR'],
                              experiment_name, 'metric_definition.json')
    try:
        with open(metric_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        current_app.logger.error(f"Error loading metric definitions: {e}")
        return {}


def load_task_definitions(experiment_name):
    task_path = os.path.join(current_app.config['EXPERIMENTS_DIR'],
                            experiment_name, 'task_definition.json')
    try:
        with open(task_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        current_app.logger.error(f"Error loading task definitions: {e}")
        return {}


def _get_results_dir(experiment_name):
    return os.path.join(current_app.config['EXPERIMENTS_DIR'], experiment_name, 'results')


def _ensure_results_dir(experiment_name):
    results_dir = _get_results_dir(experiment_name)
    os.makedirs(results_dir, exist_ok=True)
    return results_dir


def _in_progress_dir(experiment_name):
    return os.path.join(_ensure_results_dir(experiment_name), 'in_progress')


def _in_progress_state_path(experiment_name, participant_id):
    return os.path.join(_in_progress_dir(experiment_name), f'{participant_id}.json')


def _scores_lock_path(experiment_name):
    return os.path.join(_ensure_results_dir(experiment_name), 'system_scores.json.lock')


def _default_in_progress_state(experiment_name, participant_id, subject_id=None):
    timestamp = datetime.now().isoformat()
    return {
        'experiment_name': experiment_name,
        'user_id': participant_id,
        'participant_id': participant_id,
        'subject_id': subject_id or participant_id,
        'current_question_index': 0,
        'responses': [],
        'created_at': timestamp,
        'updated_at': timestamp
    }


@contextmanager
def _locked_json_state(lock_path):
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    with open(lock_path, 'a+', encoding='utf-8') as lock_handle:
        _lock_file(lock_handle)
        try:
            yield
        finally:
            _unlock_file(lock_handle)


@contextmanager
def locked_in_progress_state(experiment_name, participant_id, subject_id=None, create_if_missing=False):
    state_path = _in_progress_state_path(experiment_name, participant_id)
    lock_path = f'{state_path}.lock'
    os.makedirs(os.path.dirname(state_path), exist_ok=True)

    with _locked_json_state(lock_path):
        if os.path.exists(state_path):
            with open(state_path, 'r', encoding='utf-8') as state_handle:
                state = json.load(state_handle)
        elif create_if_missing:
            state = _default_in_progress_state(experiment_name, participant_id, subject_id=subject_id)
        else:
            state = None

        if state is not None:
            state.setdefault('experiment_name', experiment_name)
            state.setdefault('user_id', participant_id)
            state.setdefault('participant_id', participant_id)
            state.setdefault('responses', [])
            state.setdefault('current_question_index', 0)
            if subject_id and not state.get('subject_id'):
                state['subject_id'] = subject_id

        yield state

        if state is not None:
            state['updated_at'] = datetime.now().isoformat()
            temp_path = f'{state_path}.tmp'
            with open(temp_path, 'w', encoding='utf-8') as state_handle:
                json.dump(state, state_handle, ensure_ascii=False, indent=2)
            os.replace(temp_path, state_path)


def initialize_in_progress_state(experiment_name, participant_id, subject_id=None):
    try:
        with locked_in_progress_state(
            experiment_name,
            participant_id,
            subject_id=subject_id,
            create_if_missing=True
        ) as state:
            state.clear()
            state.update(_default_in_progress_state(experiment_name, participant_id, subject_id=subject_id))
        return True
    except Exception as e:
        current_app.logger.error(f"Error initializing in-progress state for {participant_id}: {e}")
        return False


def load_in_progress_state(experiment_name, participant_id):
    try:
        with locked_in_progress_state(experiment_name, participant_id, create_if_missing=False) as state:
            if state is None:
                return None
            return json.loads(json.dumps(state))
    except Exception as e:
        current_app.logger.error(f"Error loading in-progress state for {participant_id}: {e}")
        return None


def update_in_progress_response(experiment_name, participant_id, question_index, response_data, advance=False, subject_id=None):
    try:
        with locked_in_progress_state(
            experiment_name,
            participant_id,
            subject_id=subject_id,
            create_if_missing=True
        ) as state:
            current_index = state.get('current_question_index', 0)
            responses = state.setdefault('responses', [])

            if question_index != current_index:
                return {
                    'success': False,
                    'stale': True,
                    'current_question_index': current_index,
                    'response_count': len(responses)
                }

            if question_index < len(responses):
                responses[question_index] = response_data
            else:
                while len(responses) < question_index:
                    responses.append(None)
                responses.append(response_data)

            if advance:
                state['current_question_index'] = current_index + 1

            return {
                'success': True,
                'stale': False,
                'current_question_index': state.get('current_question_index', current_index),
                'response_count': len(responses)
            }
    except Exception as e:
        current_app.logger.error(f"Error updating in-progress response for {participant_id}: {e}")
        return {
            'success': False,
            'stale': False,
            'error': str(e)
        }


def set_in_progress_question_index(experiment_name, participant_id, question_index):
    try:
        with locked_in_progress_state(experiment_name, participant_id, create_if_missing=False) as state:
            if state is None:
                return False
            state['current_question_index'] = max(0, question_index)
        return True
    except Exception as e:
        current_app.logger.error(f"Error setting question index for {participant_id}: {e}")
        return False


def clear_in_progress_state(experiment_name, participant_id):
    state_path = _in_progress_state_path(experiment_name, participant_id)
    lock_path = f'{state_path}.lock'
    try:
        with _locked_json_state(lock_path):
            if os.path.exists(state_path):
                os.remove(state_path)
        if os.path.exists(lock_path):
            os.remove(lock_path)
        return True
    except Exception as e:
        current_app.logger.error(f"Error clearing in-progress state for {participant_id}: {e}")
        return False


def append_response_to_jsonl(experiment_name, participant_id, response_data):
    """Append a single response to the participant's JSONL file immediately after each question."""
    results_dir = _ensure_results_dir(experiment_name)
    jsonl_path = os.path.join(results_dir, f'user_{participant_id}.jsonl')
    lock_path = f'{jsonl_path}.lock'

    payload = dict(response_data)
    payload['timestamp'] = datetime.now().isoformat()
    payload['participant_id'] = participant_id

    try:
        with _locked_json_state(lock_path):
            with open(jsonl_path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(payload, ensure_ascii=False) + '\n')
        return True
    except Exception as e:
        current_app.logger.error(f"Error appending response to JSONL for {participant_id}: {e}")
        return False


def get_participant_progress(experiment_name, participant_id):
    """Get progress information for a participant. Works even without a session."""
    result = {
        'exists': False,
        'is_completed': False,
        'last_answer_time': None,
        'completed_count': 0,
        'total_questions': 0,
        'answered_indices': [],
        'current_question_index': 0
    }

    if is_user_completed(experiment_name, participant_id):
        result['exists'] = True
        result['is_completed'] = True
        return result

    state = load_in_progress_state(experiment_name, participant_id)
    if state is None:
        return result

    result['exists'] = True
    result['last_answer_time'] = state.get('updated_at')
    result['current_question_index'] = state.get('current_question_index', 0)

    responses = state.get('responses', [])
    answered = []
    for i, r in enumerate(responses):
        if r is not None:
            answered.append(i)
    result['answered_indices'] = answered
    result['completed_count'] = len(answered)

    questions = load_questions(experiment_name, participant_id)
    result['total_questions'] = len(questions) if questions else 0

    return result


def archive_participant_state(experiment_name, participant_id):
    """Archive existing state and JSONL before a restart."""
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    results_dir = _ensure_results_dir(experiment_name)

    state_path = _in_progress_state_path(experiment_name, participant_id)
    if os.path.exists(state_path):
        archive_path = f'{state_path}.archived_{timestamp}'
        os.rename(state_path, archive_path)

    jsonl_path = os.path.join(results_dir, f'user_{participant_id}.jsonl')
    if os.path.exists(jsonl_path):
        archive_path = f'{jsonl_path}.archived_{timestamp}'
        os.rename(jsonl_path, archive_path)

    lock_path = f'{state_path}.lock'
    if os.path.exists(lock_path):
        try:
            os.remove(lock_path)
        except OSError:
            pass

    return True


def save_user_responses(experiment_name, participant_id, all_responses):
    """Save all user responses to file at once (legacy fallback)."""
    results_dir = _ensure_results_dir(experiment_name)

    try:
        os.makedirs(results_dir, exist_ok=True)
    except Exception as e:
        current_app.logger.error(f"Failed to create results directory: {e}")
        return False

    user_file = os.path.join(results_dir, f'user_{participant_id}.jsonl')

    current_app.logger.info(f"Saving {len(all_responses)} responses for participant {participant_id} to {user_file}")

    try:
        with open(user_file, 'w', encoding='utf-8') as f:
            if HAS_FCNTL:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)

            for response in all_responses:
                payload = dict(response)
                payload['timestamp'] = datetime.now().isoformat()
                payload['participant_id'] = participant_id
                f.write(json.dumps(payload, ensure_ascii=False) + '\n')

            if HAS_FCNTL:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

        current_app.logger.info(f"Successfully saved responses to {user_file}")
        return True
    except Exception as e:
        current_app.logger.error(f"Error saving user responses: {e}")
        return False


def mark_user_completed(experiment_name, participant_id, subject_id=None):
    results_dir = _ensure_results_dir(experiment_name)
    completed_file = os.path.join(results_dir, 'completed_users.log')

    current_app.logger.info(f"Marking participant {participant_id} as completed in {completed_file}")

    try:
        with open(completed_file, 'a', encoding='utf-8') as f:
            if HAS_FCNTL:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            f.write(f"{participant_id},{datetime.now().isoformat()}\n")
            if HAS_FCNTL:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

        current_app.logger.info(f"Successfully marked participant {participant_id} as completed")
        if subject_id:
            mark_subject_completed(experiment_name, participant_id, subject_id)
        return True
    except Exception as e:
        current_app.logger.error(f"Error marking user completed: {e}")
        return False


def is_user_completed(experiment_name, participant_id):
    results_dir = _get_results_dir(experiment_name)
    completed_file = os.path.join(results_dir, 'completed_users.log')

    if not os.path.exists(completed_file):
        return False

    try:
        with open(completed_file, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip().startswith(participant_id + ','):
                    return True
    except Exception as e:
        current_app.logger.error(f"Error checking user completion: {e}")

    return False


def calculate_system_scores(experiment_name):
    from app.admin.analysis_tools import build_system_score_report

    report = build_system_score_report(experiment_name)
    current_app.logger.info(
        "Calculated system score report for %s with %s systems",
        experiment_name,
        len(report.get('systems', {}))
    )
    return report


def save_system_scores(experiment_name, system_scores):
    results_dir = _ensure_results_dir(experiment_name)
    scores_file = os.path.join(results_dir, 'system_scores.json')

    try:
        with _locked_json_state(_scores_lock_path(experiment_name)):
            temp_path = f'{scores_file}.tmp'
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(system_scores, f, ensure_ascii=False, indent=2)
            os.replace(temp_path, scores_file)
        return True
    except Exception as e:
        current_app.logger.error(f"Error saving system scores: {e}")
        return False


def refresh_system_scores(experiment_name):
    scores_file = os.path.join(_ensure_results_dir(experiment_name), 'system_scores.json')
    try:
        with _locked_json_state(_scores_lock_path(experiment_name)):
            system_scores = calculate_system_scores(experiment_name)
            temp_path = f'{scores_file}.tmp'
            with open(temp_path, 'w', encoding='utf-8') as handle:
                json.dump(system_scores, handle, ensure_ascii=False, indent=2)
            os.replace(temp_path, scores_file)

        current_app.logger.info(f"Successfully refreshed system scores for {experiment_name}")
        return True
    except Exception as e:
        current_app.logger.error(f"Error refreshing system scores: {e}")
        return False
