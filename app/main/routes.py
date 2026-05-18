import os
from copy import deepcopy
from flask import render_template, request, session, redirect, url_for, jsonify, current_app, flash
from app.main import bp
from app.main.utils import (
    get_available_experiments, load_questions,
    load_metric_definitions, load_task_definitions, save_user_responses,
    mark_user_completed, is_user_completed, get_experiment_metadata,
    initialize_in_progress_state, load_in_progress_state, update_in_progress_response,
    set_in_progress_question_index, clear_in_progress_state, refresh_system_scores,
    get_participant_progress, append_response_to_jsonl, archive_participant_state
)
from app.main.audio_utils import get_cached_mel_spectrogram
from app.main.video_utils import get_cached_composite_video
from app.main.subject_pool import (
    get_subject_pool_config,
    get_tag_definitions,
    parse_tagged_content,
    resolve_subject_pool_asset_path,
    uses_subject_pool,
    validate_subject_id
)


DEFAULT_UI_LANGUAGE = 'zh'
SUPPORTED_UI_LANGUAGES = {'zh', 'en'}

QUESTION_UI_TEXT = {
    'zh': {
        'page_title': 'Audio Evaluation Experiment',
        'subject_pool_main_title': 'Audio Evaluation',
        'default_main_title': 'Audio Evaluation Test',
        'group_title': 'Group {current} of {total}',
        'default_test_title': '{task_type} Test ({current} of {total})',
        'subject_label': 'Subject',
        'category_label': 'Category',
        'audio_label': 'Audio',
        'text_content_label': 'Text Content',
        'reference_label': 'Reference',
        'input_audio_label': 'Input Audio',
        'play': 'Play',
        'stop': 'Stop',
        'previous': 'Previous',
        'next': 'Next',
        'submit': 'Submit',
        'next_button_ready': 'Next Question',
        'submit_button_ready': 'Submit',
        'complete_all_ratings': 'Please complete all ratings',
        'audio_controls_title': 'Audio Playback Controls',
        'volume': 'Volume',
        'loop': 'Loop',
        'auto_return': 'Auto Return',
        'footer_features': 'Available HTML5 browser features: WebAudioAPI, BlobAPI, WAV, FLAC, Vorbis, MP3, AAC',
        'footer_created_with': 'This listening test has been created with Audio Evaluation Platform.',
        'submitting': 'Submitting...',
        'spectrogram': 'Spectrogram',
        'close': 'Close',
        'audio_not_supported': 'Your browser does not support audio playback.',
        'video_not_supported': 'Your browser does not support video playback.',
        'reference_spectrogram_title': 'Reference Audio Spectrogram',
        'input_spectrogram_title': 'Input Audio Spectrogram',
        'submission_failed': 'Submission failed: ',
        'unknown_error': 'Unknown error',
        'submission_failed_network': 'Submission failed, please check your network connection.',
        'submission_timeout': 'Request timed out. Your answer may have been saved. Reload to check?',
        'previous_failed': 'Failed to go to the previous question: ',
        'previous_failed_network': 'Failed to go to the previous question, please check your network connection.'
    },
    'en': {
        'page_title': 'Audio Evaluation Experiment',
        'subject_pool_main_title': 'Audio Evaluation',
        'default_main_title': 'Audio Evaluation Test',
        'group_title': 'Group {current} of {total}',
        'default_test_title': '{task_type} Test ({current} of {total})',
        'subject_label': 'Subject',
        'category_label': 'Category',
        'audio_label': 'Audio',
        'text_content_label': 'Text Content',
        'reference_label': 'Reference',
        'input_audio_label': 'Input Audio',
        'play': 'Play',
        'stop': 'Stop',
        'previous': 'Previous',
        'next': 'Next',
        'submit': 'Submit',
        'next_button_ready': 'Next Question',
        'submit_button_ready': 'Submit',
        'complete_all_ratings': 'Please complete all ratings',
        'audio_controls_title': 'Audio Playback Controls',
        'volume': 'Volume',
        'loop': 'Loop',
        'auto_return': 'Auto Return',
        'footer_features': 'Available HTML5 browser features: WebAudioAPI, BlobAPI, WAV, FLAC, Vorbis, MP3, AAC',
        'footer_created_with': 'This listening test has been created with Audio Evaluation Platform.',
        'submitting': 'Submitting...',
        'spectrogram': 'Spectrogram',
        'close': 'Close',
        'audio_not_supported': 'Your browser does not support audio playback.',
        'video_not_supported': 'Your browser does not support video playback.',
        'reference_spectrogram_title': 'Reference Audio Spectrogram',
        'input_spectrogram_title': 'Input Audio Spectrogram',
        'submission_failed': 'Submission failed: ',
        'unknown_error': 'Unknown error',
        'submission_failed_network': 'Submission failed, please check your network connection.',
        'submission_timeout': 'Request timed out. Your answer may have been saved. Reload to check?',
        'previous_failed': 'Failed to go to the previous question: ',
        'previous_failed_network': 'Failed to go to the previous question, please check your network connection.'
    }
}

TASK_DESCRIPTION_TRANSLATIONS = {
    'mecat': {
        'en': 'Please rate the three generated audio samples based on the text prompt for both overall quality and text relevance.'
    }
}

METRIC_TRANSLATIONS = {
    'en': {
        'OVL': {
            'question_description': 'Overall Quality - Please evaluate the overall quality and perceived realism of the audio. Consider both the intrinsic quality of each sound element (speech, sound effects, music) and, when multiple sounds are present, how natural and harmonious their mix is.',
            'score_examples': {
                '1': 'Very poor. The audio contains severe noise, clipping, or strong AI-generated artifacts and feels completely unrealistic. If multiple sounds are mixed, the result is extremely chaotic, heavily conflicting, and unbearable to hear.',
                '2': 'Poor. Individual sounds have obvious artifacts, distortion, or unnaturalness and clearly sound generated. If multiple sounds are mixed, they feel crudely stitched together, interfere with each other, or are severely imbalanced in volume, making the result uncomfortable to hear.',
                '3': 'Average. Individual sounds are basically clear, with occasional minor noise or AI artifacts, and only moderate realism. If multiple sounds are mixed, the parts are distinguishable and do not severely clash, but the layering is weak and the result feels ordinary.',
                '4': 'Good. Individual sounds are clear and natural, and the listening experience is close to a real acoustic environment. If multiple sounds are mixed, they are blended fairly well, with a clear sense of foreground and background, resulting in a comfortable and harmonious sound.',
                '5': 'Excellent. The audio quality is outstanding, with almost no AI artifacts and a highly realistic sound. If multiple sounds are mixed, all elements are integrated beautifully with rich layering, comparable to real-world field recordings or professional film and TV sound production, and highly immersive.'
            }
        },
        'REL': {
            'question_description': 'Relevance - Please evaluate how well the generated audio matches the input text, including whether it contains the requested dialogue, sound effects, music style, recording environment, and overall atmosphere.',
            'score_examples': {
                '1': 'Completely irrelevant. The generated audio has nothing to do with the input text, and all required elements are wrong or missing.',
                '2': 'Low relevance. Most key descriptions are missing. For example, the dialogue may be completely incorrect, or the specified sound effects or music style may be absent.',
                '3': 'Basically relevant. The audio matches the main intent of the text and includes the major sound elements, but some specific audio elements are still missing.',
                '4': 'Highly relevant. Most of the text description is reproduced accurately. The speech, sound effects, music, and recording environment are basically correct, with only minor deviations in detail.',
                '5': 'Perfect match. All detailed requirements of the text are reproduced accurately. The elements are complete, the pronunciation is correct, and the audio fully matches the atmosphere and emotion described in the text.'
            }
        }
    }
}

SUBJECT_POOL_UI_TEXT = {
    'zh': {
        'notice_html': '<strong>重要提示：</strong> 中文翻译仅作为辅助参考。如果中文 prompt 与英文 prompt 存在不一致，请始终以英文 prompt 为准。',
        'principle_html': '<strong>核心评分原则：</strong> 本次评测的音频生成系统的核心目标是生成如同真实世界录制的具有丰富声学信息的音频场景。请务必将“<span class=\"beaqlejs-reality-emphasis\">真实感</span>”作为核心考量，给予听感逼真、自然度高的音频更高的分数。',
        'prompt_card_title_en': 'English Prompt',
        'prompt_card_title_zh': '中文 Prompt',
        'empty_prompt_value': '无',
        'score_guide_title': '评分说明'
    },
    'en': {
        'notice_html': '',
        'principle_html': '<strong>Core Rating Principle:</strong> The main goal of the systems in this evaluation is to generate audio scenes with rich acoustic information that sound like they were recorded in the real world. Please treat <span class=\"beaqlejs-reality-emphasis\">realism</span> as a core criterion, and give higher scores to audio that sounds more realistic and natural.',
        'prompt_card_title_en': 'English Prompt',
        'prompt_card_title_zh': 'Chinese Prompt',
        'empty_prompt_value': 'None',
        'score_guide_title': 'Scoring Guide'
    }
}


def get_ui_language():
    language = session.get('ui_language', DEFAULT_UI_LANGUAGE)
    return language if language in SUPPORTED_UI_LANGUAGES else DEFAULT_UI_LANGUAGE


def get_question_ui_text(ui_language):
    return QUESTION_UI_TEXT.get(ui_language, QUESTION_UI_TEXT[DEFAULT_UI_LANGUAGE])


def localize_metric_definitions(metric_definitions, ui_language):
    if ui_language != 'en':
        return metric_definitions

    localized = deepcopy(metric_definitions)
    translations = METRIC_TRANSLATIONS.get(ui_language, {})

    for metric_name, metric_def in localized.items():
        translated = translations.get(metric_name)
        if translated:
            metric_def['question_description'] = translated['question_description']
            metric_def['score_examples'] = translated['score_examples']

    return localized


def localize_task_description(task_type, task_definitions, ui_language):
    task_definition = task_definitions.get(task_type, {})
    if ui_language != 'en':
        return task_definition.get('description', '')

    translated = TASK_DESCRIPTION_TRANSLATIONS.get(task_type, {}).get(ui_language)
    if translated:
        return translated

    if ui_language == 'en' and task_definition.get('description_en'):
        return task_definition['description_en']
    return task_definition.get('description', '')


def build_prompt_sections(question, experiment_name, ui_language):
    if question.get('ui_mode') not in ('mecat_subject_pool', 'tagged_content'):
        return []

    raw_sections = parse_tagged_content(
        question.get('content', '') if ui_language == 'en' else question.get('translated_content', ''),
        experiment_name
    )

    label_key = 'label_en' if ui_language == 'en' else 'label_zh'
    localized_sections = []
    for section in raw_sections:
        localized_section = dict(section)
        localized_section['display_label'] = section.get(label_key, section.get('key', '').upper())
        localized_sections.append(localized_section)

    return localized_sections


def get_display_system_name(system_name, ui_language):
    return system_name


def get_subject_pool_ui_text(ui_language):
    return SUBJECT_POOL_UI_TEXT.get(ui_language, SUBJECT_POOL_UI_TEXT['zh'])


def _setup_session(participant_id, experiment_name, subject_id=None):
    """Set up session with permanent flag for stability."""
    session.permanent = True
    session['user_id'] = participant_id
    session['participant_id'] = participant_id
    session['experiment_name'] = experiment_name
    session['ui_language'] = get_ui_language()
    session['subject_id'] = subject_id or participant_id


@bp.route('/ui-language', methods=['POST'])
def set_ui_language():
    language = request.form.get('language', DEFAULT_UI_LANGUAGE)
    session['ui_language'] = language if language in SUPPORTED_UI_LANGUAGES else DEFAULT_UI_LANGUAGE

    next_url = request.form.get('next_url') or url_for('main.welcome')
    if not next_url.startswith('/') or next_url.startswith('//'):
        next_url = url_for('main.welcome')

    return redirect(next_url)


@bp.route('/')
def welcome():
    experiments = get_available_experiments()
    experiment_details = {
        experiment_name: get_experiment_metadata(experiment_name)
        for experiment_name in experiments
    }
    return render_template(
        'main/welcome.html',
        experiments=experiments,
        experiment_details=experiment_details,
        selected_experiment_metrics={},
        ui_language=get_ui_language()
    )


@bp.route('/experiment/<experiment_name>')
def experiment_verification(experiment_name):
    experiments = get_available_experiments()
    if experiment_name not in experiments:
        return redirect(url_for('main.welcome'))

    experiment_details = {
        name: get_experiment_metadata(name)
        for name in experiments
    }
    selected_experiment_metrics = load_metric_definitions(experiment_name)

    return render_template(
        'main/welcome.html',
        experiments=experiments,
        selected_experiment=experiment_name,
        experiment_details=experiment_details,
        selected_experiment_meta=experiment_details.get(experiment_name),
        selected_experiment_metrics=selected_experiment_metrics,
        ui_language=get_ui_language()
    )


@bp.route('/experiment/<experiment_name>/check_progress')
def check_progress(experiment_name):
    """AJAX endpoint to check participant progress."""
    participant_id = request.args.get('participant_id', '').strip()
    if not participant_id:
        return jsonify({'error': 'Missing participant_id'}), 400

    experiments = get_available_experiments()
    if experiment_name not in experiments:
        return jsonify({'error': 'Experiment not found'}), 404

    if uses_subject_pool(experiment_name) and not validate_subject_id(experiment_name, participant_id):
        return jsonify({'error': 'Invalid participant ID for this experiment', 'valid_id': False}), 400

    progress = get_participant_progress(experiment_name, participant_id)
    progress['valid_id'] = True
    return jsonify(progress)


@bp.route('/experiment/<experiment_name>/start', methods=['POST'])
def start_experiment(experiment_name):
    """Start or resume an experiment with a participant-provided ID."""
    experiments = get_available_experiments()
    if experiment_name not in experiments:
        return redirect(url_for('main.welcome'))

    participant_id = request.form.get('participant_id', '').strip()
    if not participant_id:
        flash('Please enter your Participant ID.')
        return redirect(url_for('main.experiment_verification', experiment_name=experiment_name))

    if uses_subject_pool(experiment_name) and not validate_subject_id(experiment_name, participant_id):
        flash(f'Invalid Participant ID: {participant_id}. Please check with the experimenter.')
        return redirect(url_for('main.experiment_verification', experiment_name=experiment_name))

    subject_id = participant_id

    progress = get_participant_progress(experiment_name, participant_id)
    if progress['is_completed']:
        flash('You have already completed this experiment. Thank you!')
        return redirect(url_for('main.experiment_verification', experiment_name=experiment_name))

    if progress['exists']:
        _setup_session(participant_id, experiment_name, subject_id)
        return redirect(url_for('main.experiment_question', experiment_name=experiment_name))

    if not initialize_in_progress_state(experiment_name, participant_id, subject_id):
        current_app.logger.error("Failed to initialize in-progress state for participant %s", participant_id)
        return "Failed to initialize experiment state", 500

    _setup_session(participant_id, experiment_name, subject_id)
    return redirect(url_for('main.experiment_question', experiment_name=experiment_name))


@bp.route('/experiment/<experiment_name>/restart', methods=['POST'])
def restart_experiment(experiment_name):
    """Restart an experiment, archiving old data."""
    experiments = get_available_experiments()
    if experiment_name not in experiments:
        return jsonify({'error': 'Experiment not found'}), 404

    participant_id = request.form.get('participant_id', '').strip()
    if not participant_id:
        return jsonify({'error': 'Missing participant_id'}), 400

    archive_participant_state(experiment_name, participant_id)

    subject_id = participant_id
    if not initialize_in_progress_state(experiment_name, participant_id, subject_id):
        return jsonify({'error': 'Failed to initialize state'}), 500

    _setup_session(participant_id, experiment_name, subject_id)
    return redirect(url_for('main.experiment_question', experiment_name=experiment_name))


@bp.route('/experiment/<experiment_name>/question')
def experiment_question(experiment_name):
    """Display experiment question."""
    participant_id = session.get('participant_id') or session.get('user_id')
    if (
        not participant_id or 'experiment_name' not in session or
        session['experiment_name'] != experiment_name
    ):
        return redirect(url_for('main.experiment_verification', experiment_name=experiment_name))

    progress_state = load_in_progress_state(experiment_name, participant_id)
    if progress_state is None:
        current_app.logger.warning("Missing in-progress state for participant %s in %s", participant_id, experiment_name)
        session.pop('user_id', None)
        session.pop('participant_id', None)
        session.pop('experiment_name', None)
        session.pop('subject_id', None)
        flash('Session expired. Please enter your ID again to resume.')
        return redirect(url_for('main.experiment_verification', experiment_name=experiment_name))

    current_index = progress_state.get('current_question_index', 0)

    if is_user_completed(experiment_name, participant_id):
        return redirect(url_for('main.thanks'))

    questions = load_questions(experiment_name, participant_id)
    metric_definitions = load_metric_definitions(experiment_name)
    task_definitions = load_task_definitions(experiment_name)
    experiment_config = get_subject_pool_config(experiment_name) if uses_subject_pool(experiment_name) else None

    if not questions:
        return "Error loading questions", 500

    if current_index >= len(questions):
        user_responses = [response for response in progress_state.get('responses', []) if response]
        current_app.logger.info(f"Experiment completed. User responses count: {len(user_responses)}")

        if user_responses:
            save_success = save_user_responses(experiment_name, participant_id, user_responses)
            if not save_success:
                return "Failed to save user responses", 500

        refresh_system_scores(experiment_name)

        mark_user_completed(experiment_name, participant_id, session.get('subject_id'))
        clear_in_progress_state(experiment_name, participant_id)
        session.pop('user_id', None)
        session.pop('participant_id', None)
        session.pop('experiment_name', None)
        session.pop('subject_id', None)
        return redirect(url_for('main.thanks'))

    current_question = questions[current_index]
    ui_language = get_ui_language()
    ui_text = get_question_ui_text(ui_language)

    if 'systems' in current_question:
        localized_systems = []
        for system in current_question['systems']:
            localized_system = dict(system)
            localized_system['display_name'] = get_display_system_name(system.get('system_name', ''), ui_language)
            localized_systems.append(localized_system)
        current_question['systems'] = localized_systems

    question_metrics = {}
    for metric in current_question.get('metrics', []):
        if metric in metric_definitions:
            question_metrics[metric] = metric_definitions[metric]
    question_metrics = localize_metric_definitions(question_metrics, ui_language)

    task_type = current_question.get('task_type', '')
    task_description = localize_task_description(task_type, task_definitions, ui_language) if task_type else ''

    mel_spectrograms = {}

    if current_question.get('show_gt_audio_mel') and current_question.get('gt_audio_path'):
        gt_mel = get_cached_mel_spectrogram(current_question['gt_audio_path'], experiment_name=experiment_name)
        if gt_mel:
            mel_spectrograms['gt_audio_mel'] = gt_mel

    if 'systems' in current_question:
        for system in current_question['systems']:
            if 'audio_path' in system:
                should_show_mel = (
                    current_question.get('task_type') == 'sr' or
                    current_question.get('show_gen_audio_mel', False)
                )

                if should_show_mel:
                    system_mel = get_cached_mel_spectrogram(system['audio_path'], experiment_name=experiment_name)
                    if system_mel:
                        mel_spectrograms[f'{system["system_id"]}_mel'] = system_mel

    if current_question.get('show_prompt_mel') and current_question.get('prompt'):
        prompt = current_question['prompt']
        if prompt.endswith('.wav') or prompt.endswith('.mp3') or prompt.endswith('.flac'):
            prompt_mel = get_cached_mel_spectrogram(prompt, experiment_name=experiment_name)
            if prompt_mel:
                mel_spectrograms['prompt_mel'] = prompt_mel

    composite_video_paths = {}
    if current_question.get('task_type') == 'v2a' and 'systems' in current_question:
        video_path = current_question.get('prompt')

        for system in current_question['systems']:
            if 'audio_path' in system:
                audio_path = system['audio_path']

                if video_path and audio_path:
                    composite_video_path = get_cached_composite_video(video_path, audio_path, experiment_name)
                    if composite_video_path:
                        composite_video_paths[system['system_id']] = composite_video_path

    user_responses = progress_state.get('responses', [])
    previous_answers = {}

    if current_index < len(user_responses):
        saved_response = user_responses[current_index]
        if saved_response and 'scores' in saved_response:
            previous_answers = saved_response['scores']

    # Build answered_indices for progress display
    answered_indices = []
    for i, r in enumerate(user_responses):
        if r is not None:
            answered_indices.append(i)

    is_last_question = (current_index + 1) >= len(questions)
    ui_mode = current_question.get('ui_mode', '')
    test_title = (
        ui_text['group_title'].format(current=current_index + 1, total=len(questions))
        if ui_mode in ('mecat_subject_pool', 'tagged_content')
        else ui_text['default_test_title'].format(
            task_type=current_question.get('task_type', '').upper(),
            current=current_index + 1,
            total=len(questions)
        )
    )

    prompt_sections = []
    content_sections_en = []
    content_sections_zh = []
    subject_pool_ui = get_subject_pool_ui_text(ui_language)
    tag_definitions = []
    welcome_sections = []
    if ui_mode in ('mecat_subject_pool', 'tagged_content'):
        content_sections_en = parse_tagged_content(current_question.get('content', ''), experiment_name)
        content_sections_zh = parse_tagged_content(current_question.get('translated_content', ''), experiment_name)
        if ui_language == 'en':
            prompt_sections = build_prompt_sections(current_question, experiment_name, ui_language)
        tag_definitions = get_tag_definitions(experiment_name)
        welcome_sections = experiment_config.get('welcome_sections', []) if experiment_config else []

    return render_template(
        'main/experiment.html',
        question=current_question,
        metrics=question_metrics,
        task_description=task_description,
        test_title=test_title,
        mel_spectrograms=mel_spectrograms,
        composite_video_paths=composite_video_paths,
        current_index=current_index + 1,
        total_questions=len(questions),
        experiment_name=experiment_name,
        show_debug_metadata=current_app.config.get('SHOW_EXPERIMENT_DEBUG_METADATA', False),
        experiment_config=experiment_config,
        ui_language=ui_language,
        ui_text=ui_text,
        subject_pool_ui=subject_pool_ui,
        prompt_sections=prompt_sections,
        content_sections_en=content_sections_en,
        content_sections_zh=content_sections_zh,
        tag_definitions=tag_definitions,
        welcome_sections=welcome_sections,
        can_go_back=current_index > 0,
        is_last_question=is_last_question,
        previous_answers=previous_answers,
        participant_id=participant_id,
        subject_id=session.get('subject_id', participant_id),
        answered_indices=answered_indices
    )


@bp.route('/experiment/<experiment_name>/submit', methods=['POST'])
def submit_answer(experiment_name):
    """Submit answer via AJAX."""
    participant_id = session.get('participant_id') or session.get('user_id')
    if (
        not participant_id or 'experiment_name' not in session or
        session['experiment_name'] != experiment_name
    ):
        return jsonify({'error': 'Invalid session'}), 400

    progress_state = load_in_progress_state(experiment_name, participant_id)
    if progress_state is None:
        return jsonify({'error': 'Missing experiment state'}), 400

    current_index = progress_state.get('current_question_index', 0)

    if is_user_completed(experiment_name, participant_id):
        return jsonify({'error': 'Already completed'}), 400

    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400

    question_index = data.get('question_index')
    if question_index is None:
        return jsonify({'error': 'Missing question index'}), 400
    if question_index != current_index:
        return jsonify({
            'error': 'Stale question state',
            'current_question_index': current_index
        }), 409

    questions = load_questions(experiment_name, participant_id)
    if current_index >= len(questions):
        return jsonify({'error': 'No more questions'}), 400

    current_question = questions[current_index]

    response_data = {
        'user_id': participant_id,
        'participant_id': participant_id,
        'experiment_name': experiment_name,
        'sample_id': current_question.get('sample_id', f'sample_{current_index}'),
        'audio_id': current_question.get('audio_id', current_question.get('sample_id', f'sample_{current_index}')),
        'subject_id': current_question.get('subject_id', session.get('subject_id')),
        'category': current_question.get('category'),
        'content': current_question.get('content'),
        'question_index': current_index,
        'task_type': current_question.get('task_type', 'unknown'),
        'scores': data.get('scores', {}),
        'response_time_ms': data.get('response_time_ms', 0)
    }

    update_result = update_in_progress_response(
        experiment_name,
        participant_id,
        current_index,
        response_data,
        advance=True,
        subject_id=session.get('subject_id')
    )
    if not update_result.get('success'):
        return jsonify({
            'error': update_result.get('error', 'Failed to store response'),
            'current_question_index': update_result.get('current_question_index', current_index)
        }), 500

    append_response_to_jsonl(experiment_name, participant_id, response_data)

    current_app.logger.info(
        "Submitted question %s for participant %s. Total responses: %s. Advanced to %s",
        current_index + 1,
        participant_id,
        update_result.get('response_count', 0),
        update_result.get('current_question_index', current_index + 1) + 1
    )

    is_last_question = (current_index + 1) >= len(questions)

    return jsonify({
        'success': True,
        'is_last_question': is_last_question,
        'next_question_index': current_index + 1
    })


@bp.route('/experiment/<experiment_name>/save', methods=['POST'])
def save_answer(experiment_name):
    """Save answer without advancing to next question (auto-save)."""
    participant_id = session.get('participant_id') or session.get('user_id')
    if (
        not participant_id or 'experiment_name' not in session or
        session['experiment_name'] != experiment_name
    ):
        return jsonify({'error': 'Invalid session'}), 400

    progress_state = load_in_progress_state(experiment_name, participant_id)
    if progress_state is None:
        return jsonify({'error': 'Missing experiment state'}), 400

    current_index = progress_state.get('current_question_index', 0)

    if is_user_completed(experiment_name, participant_id):
        return jsonify({'error': 'Already completed'}), 400

    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400

    question_index = data.get('question_index')
    if question_index is None:
        return jsonify({'error': 'Missing question index'}), 400
    if question_index != current_index:
        current_app.logger.info(
            "Ignored stale autosave for participant %s on question %s; current question is %s",
            participant_id,
            question_index + 1,
            current_index + 1
        )
        return jsonify({
            'success': True,
            'ignored': True,
            'current_question_index': current_index
        })

    questions = load_questions(experiment_name, participant_id)
    if current_index >= len(questions):
        return jsonify({'error': 'No more questions'}), 400

    current_question = questions[current_index]

    response_data = {
        'user_id': participant_id,
        'participant_id': participant_id,
        'experiment_name': experiment_name,
        'sample_id': current_question.get('sample_id', f'sample_{current_index}'),
        'audio_id': current_question.get('audio_id', current_question.get('sample_id', f'sample_{current_index}')),
        'subject_id': current_question.get('subject_id', session.get('subject_id')),
        'category': current_question.get('category'),
        'content': current_question.get('content'),
        'question_index': current_index,
        'task_type': current_question.get('task_type', 'unknown'),
        'scores': data.get('scores', {}),
        'response_time_ms': data.get('response_time_ms', 0)
    }

    update_result = update_in_progress_response(
        experiment_name,
        participant_id,
        current_index,
        response_data,
        advance=False,
        subject_id=session.get('subject_id')
    )
    if not update_result.get('success'):
        return jsonify({'error': update_result.get('error', 'Failed to save answer')}), 500

    return jsonify({
        'success': True,
        'message': 'Answer saved successfully'
    })


@bp.route('/experiment/<experiment_name>/previous', methods=['POST'])
def go_to_previous_question(experiment_name):
    """Go to previous question."""
    participant_id = session.get('participant_id') or session.get('user_id')
    if (
        not participant_id or 'experiment_name' not in session or
        session['experiment_name'] != experiment_name
    ):
        return jsonify({'error': 'Invalid session'}), 400

    progress_state = load_in_progress_state(experiment_name, participant_id)
    if progress_state is None:
        return jsonify({'error': 'Missing experiment state'}), 400

    current_index = progress_state.get('current_question_index', 0)

    if current_index > 0:
        if not set_in_progress_question_index(experiment_name, participant_id, current_index - 1):
            return jsonify({'error': 'Failed to update question index'}), 500
        return jsonify({
            'success': True,
            'previous_question_index': current_index - 1
        })
    else:
        return jsonify({'error': 'Already at first question'}), 400


@bp.route('/experiments/<experiment_name>/<path:filename>')
def experiment_file(experiment_name, filename):
    """Serve files from experiment directories."""
    from flask import send_from_directory

    experiments = get_available_experiments()
    if experiment_name not in experiments:
        return "Experiment not found", 404

    if uses_subject_pool(experiment_name):
        asset_path = resolve_subject_pool_asset_path(experiment_name, filename)
        if not os.path.exists(asset_path):
            return "File not found", 404

        try:
            return send_from_directory(os.path.dirname(asset_path), os.path.basename(asset_path))
        except Exception as e:
            current_app.logger.error(f"Error serving subject pool asset: {e}")
            return f"Error serving file: {str(e)}", 500

    experiment_dir = os.path.join(current_app.config['EXPERIMENTS_DIR'], experiment_name)

    requested_path = os.path.join(experiment_dir, filename)
    if not os.path.abspath(requested_path).startswith(os.path.abspath(experiment_dir)):
        return "Access denied", 403

    if not os.path.exists(requested_path):
        return "File not found", 404

    try:
        abs_experiment_dir = os.path.abspath(experiment_dir)
        return send_from_directory(abs_experiment_dir, filename)
    except Exception as e:
        current_app.logger.error(f"Error serving file: {e}")
        return f"Error serving file: {str(e)}", 500


@bp.route('/thanks')
def thanks():
    return render_template('main/thanks.html')
