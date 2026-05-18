import json
import os
from io import BytesIO
import base64

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd
from flask import current_app


def _results_dir(experiment_name):
    return os.path.join(current_app.config['EXPERIMENTS_DIR'], experiment_name, 'results')


def _safe_stats(series):
    cleaned = series.dropna()
    if cleaned.empty:
        return None

    std_val = float(cleaned.std())
    if pd.isna(std_val):
        std_val = 0.0

    return {
        'count': int(cleaned.count()),
        'mean': float(cleaned.mean()),
        'std': std_val,
        'min': float(cleaned.min()),
        'max': float(cleaned.max()),
        'median': float(cleaned.median()),
        'q25': float(cleaned.quantile(0.25)),
        'q75': float(cleaned.quantile(0.75))
    }


def get_completed_users_for_experiment(experiment_name):
    """Get list of users who completed all questions in the experiment."""
    from app.main.utils import load_questions

    questions = load_questions(experiment_name)
    if not questions:
        return set()

    expected_questions = len(questions)
    results_dir = _results_dir(experiment_name)
    if not os.path.exists(results_dir):
        return set()

    completed_users = set()
    for filename in os.listdir(results_dir):
        if not filename.startswith('user_') or not filename.endswith('.jsonl'):
            continue

        path = os.path.join(results_dir, filename)
        try:
            with open(path, 'r', encoding='utf-8') as handle:
                responses = [json.loads(line) for line in handle if line.strip()]
        except Exception as exc:
            current_app.logger.error(f'Error checking completion for {filename}: {exc}')
            continue

        if len(responses) >= expected_questions and responses:
            user_id = responses[0].get('user_id')
            if user_id:
                completed_users.add(user_id)

    return completed_users


def load_experiment_results(experiment_name, only_completed_users=True):
    """Load experiment results into long-format rows: one row per system per response."""
    results_dir = _results_dir(experiment_name)
    if not os.path.exists(results_dir):
        return pd.DataFrame()

    completed_users = set()
    if only_completed_users:
        completed_users = get_completed_users_for_experiment(experiment_name)
        if not completed_users:
            return pd.DataFrame()

    rows = []
    for filename in os.listdir(results_dir):
        if not filename.startswith('user_') or not filename.endswith('.jsonl'):
            continue

        file_path = os.path.join(results_dir, filename)
        try:
            with open(file_path, 'r', encoding='utf-8') as handle:
                for line in handle:
                    stripped = line.strip()
                    if not stripped:
                        continue

                    payload = json.loads(stripped)
                    user_id = payload.get('user_id')
                    if only_completed_users and user_id not in completed_users:
                        continue

                    base_row = {
                        'user_id': user_id,
                        'experiment_name': payload.get('experiment_name'),
                        'sample_id': payload.get('sample_id'),
                        'audio_id': payload.get('audio_id', payload.get('sample_id')),
                        'subject_id': payload.get('subject_id'),
                        'category': payload.get('category'),
                        'question_index': payload.get('question_index'),
                        'task_type': payload.get('task_type'),
                        'response_time_ms': payload.get('response_time_ms'),
                        'timestamp': payload.get('timestamp')
                    }

                    scores = payload.get('scores', {}) or {}
                    if isinstance(scores, dict):
                        for system_id, metric_scores in scores.items():
                            row = dict(base_row)
                            row['system_id'] = system_id
                            for metric_name, score in (metric_scores or {}).items():
                                row[f'score_{metric_name}'] = score
                            rows.append(row)
        except Exception as exc:
            current_app.logger.error(f'Error loading {filename}: {exc}')

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)

    # Deduplicate: per-question JSONL recording may produce duplicate entries
    # when a user re-answers a question. Keep the last entry per (user_id, question_index, system_id).
    dedup_cols = ['user_id', 'question_index', 'system_id']
    if all(col in df.columns for col in dedup_cols):
        df = df.drop_duplicates(subset=dedup_cols, keep='last')

    return df


def get_experiment_statistics(experiment_name, metric=None, task_type=None):
    """Get overall statistics for experiment data."""
    df = load_experiment_results(experiment_name, only_completed_users=True)

    if df.empty:
        return {
            'total_responses': 0,
            'unique_users': 0,
            'unique_questions': 0,
            'metrics_stats': {},
            'task_type_stats': {},
            'error': 'No data found'
        }

    if task_type and 'task_type' in df.columns:
        df = df[df['task_type'] == task_type]

    score_columns = [col for col in df.columns if col.startswith('score_')]

    stats = {
        'total_responses': len(df),
        'unique_users': int(df['user_id'].nunique()) if 'user_id' in df.columns else 0,
        'unique_questions': int(df['sample_id'].nunique()) if 'sample_id' in df.columns else 0,
        'metrics_stats': {},
        'task_type_stats': {}
    }

    for col in score_columns:
        metric_name = col.replace('score_', '')
        if metric and metric != metric_name:
            continue

        metric_stats = _safe_stats(df[col])
        if metric_stats:
            stats['metrics_stats'][metric_name] = metric_stats

    if 'task_type' in df.columns and not task_type:
        for current_task_type, task_df in df.groupby('task_type'):
            task_stats = {
                'total_responses': len(task_df),
                'unique_users': int(task_df['user_id'].nunique()) if 'user_id' in task_df.columns else 0,
                'unique_questions': int(task_df['sample_id'].nunique()) if 'sample_id' in task_df.columns else 0,
                'metrics_stats': {}
            }

            for col in score_columns:
                metric_name = col.replace('score_', '')
                metric_stats = _safe_stats(task_df[col])
                if metric_stats:
                    task_stats['metrics_stats'][metric_name] = metric_stats

            stats['task_type_stats'][current_task_type] = task_stats

    return stats


def generate_score_distribution_plot(experiment_name, metric, task_type=None):
    """Generate score distribution histogram for a specific metric."""
    df = load_experiment_results(experiment_name, only_completed_users=True)
    if df.empty:
        return None

    if task_type and 'task_type' in df.columns:
        df = df[df['task_type'] == task_type]

    score_col = f'score_{metric}'
    if score_col not in df.columns:
        return None

    data = df[score_col].dropna()
    if data.empty:
        return None

    plt.figure(figsize=(8, 5))
    plt.style.use('default')
    plt.hist(data, bins=range(1, 7), alpha=0.75, edgecolor='black', align='left', color='#2f6fab')
    plt.xlabel('Score')
    plt.ylabel('Frequency')
    plt.xticks(range(1, 6))
    plt.grid(True, alpha=0.3)

    if task_type:
        plt.title(f'{metric} Score Distribution - {task_type.upper()}')
    else:
        plt.title(f'{metric} Score Distribution')

    plt.text(
        0.02,
        0.98,
        f'Mean: {data.mean():.2f}\nStd: {data.std():.2f}\nN: {len(data)}',
        transform=plt.gca().transAxes,
        verticalalignment='top',
        bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.8)
    )

    buffer = BytesIO()
    plt.savefig(buffer, format='png', dpi=80, bbox_inches='tight', facecolor='white', edgecolor='none')
    buffer.seek(0)
    encoded = base64.b64encode(buffer.getvalue()).decode()
    plt.close()
    return encoded


def get_task_type_summary(experiment_name):
    """Get summary statistics grouped by task type."""
    df = load_experiment_results(experiment_name)
    if df.empty or 'task_type' not in df.columns:
        return {}

    summary = {}
    for task_type, task_df in df.groupby('task_type'):
        task_summary = {
            'total_responses': len(task_df),
            'unique_questions': int(task_df['sample_id'].nunique()) if 'sample_id' in task_df.columns else 0,
            'metrics': {}
        }

        for col in [column for column in task_df.columns if column.startswith('score_')]:
            metric_name = col.replace('score_', '')
            metric_stats = _safe_stats(task_df[col])
            if metric_stats:
                task_summary['metrics'][metric_name] = {
                    'count': metric_stats['count'],
                    'mean': metric_stats['mean'],
                    'std': metric_stats['std']
                }

        summary[task_type] = task_summary

    return summary


def build_system_score_report(experiment_name):
    """Build per-system summary with optional category breakdowns."""
    df = load_experiment_results(experiment_name, only_completed_users=True)
    if df.empty:
        return {
            'systems': {},
            'categories': [],
            'has_categories': False
        }

    score_columns = [col for col in df.columns if col.startswith('score_')]
    category_values = sorted([value for value in df['category'].dropna().unique()]) if 'category' in df.columns else []
    has_categories = bool(category_values)

    systems = {}
    grouped = df.groupby('system_id') if 'system_id' in df.columns else [('all', df)]
    for system_id, system_df in grouped:
        systems[system_id] = {'metrics': {}}
        for col in score_columns:
            metric_name = col.replace('score_', '')
            metric_frame = system_df[['category', col]].dropna(subset=[col]).copy()
            if metric_frame.empty:
                continue

            overall_stats = _safe_stats(metric_frame[col])
            if not overall_stats:
                continue

            category_stats = {}
            weighted_total = 0.0
            weighted_count = 0
            category_means = []

            if has_categories:
                for category_name, category_df in metric_frame.groupby('category'):
                    stats = _safe_stats(category_df[col])
                    if not stats:
                        continue
                    category_stats[category_name] = stats
                    weighted_total += stats['mean'] * stats['count']
                    weighted_count += stats['count']
                    category_means.append(stats['mean'])

            weighted_mean = weighted_total / weighted_count if weighted_count else overall_stats['mean']
            category_mean = sum(category_means) / len(category_means) if category_means else overall_stats['mean']

            systems[system_id]['metrics'][metric_name] = {
                'overall': overall_stats,
                'weighted_mean': float(weighted_mean),
                'category_mean': float(category_mean),
                'categories': category_stats
            }

    return {
        'systems': systems,
        'categories': category_values,
        'has_categories': has_categories
    }


def get_completed_users_count(experiment_name):
    """Get count of users who completed all questions in the experiment."""
    return len(get_completed_users_for_experiment(experiment_name))
