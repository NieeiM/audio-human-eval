# Audio Human Eval

A web-based platform for conducting subjective audio quality evaluations. Participants rate audio samples from multiple systems using configurable metrics (e.g., MOS, OVL, REL) on a 1-5 scale.

## Features

- **Configuration-driven experiments** - Define experiments via YAML/JSON, no code changes needed
- **Two experiment modes** - Simple mode (all users do the same questions) and subject pool mode (per-participant question sets)
- **Blind evaluation** - System identities are randomized and anonymized per participant
- **Persistent participant identity** - Participants enter their assigned ID; progress survives session loss
- **Real-time per-question recording** - Each answer is immediately persisted to JSONL
- **Resume capability** - Participants can close the browser and resume later by re-entering their ID
- **Bilingual UI** - Chinese/English interface switching
- **Admin dashboard** - Real-time statistics, per-system score reports, distribution charts
- **Mel spectrogram visualization** and **V2A composite video** support

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Generate demo audio (optional - already included)
python scripts/generate_demo_audio.py

# Run the server
python run.py
```

Visit `http://localhost:8080` to see the demo experiment.

## Usage Flow

1. Select an experiment on the welcome page
2. Enter your assigned Participant ID (e.g., `test001`)
3. If you have previous progress, choose to resume or restart
4. Rate each audio sample using the sliders
5. Answers are saved automatically and recorded per-question

## Adding a New Experiment

Create a directory under `experiments/` with:

### Simple mode (all participants do the same questions)

```
experiments/my_experiment/
  manifest.yaml          # Question definitions
  metric_definition.json # Metric rubrics (1-5 scale)
  task_definition.json   # Task type descriptions
  audio/                 # Audio files referenced in manifest
```

### Subject pool mode (per-participant question sets)

```
experiments/my_experiment/
  experiment_config.json   # Pool configuration
  metric_definition.json
  task_definition.json
  manifest/                # Per-subject JSONL files (sub001.jsonl, etc.)
  data/                    # Audio files
```

See `experiments/demo_experiment/` for a working example.

## Configuration

Key settings in `config.py`:

| Setting | Default | Description |
|---------|---------|-------------|
| `SECRET_KEY` | env or fallback | Flask session signing key |
| `PERMANENT_SESSION_LIFETIME` | 24 hours | Session cookie lifetime |
| `EXPERIMENTS_DIR` | `experiments` | Base directory for experiment data |
| `ADMIN_VERIFICATION_CODE` | `admin2024` | Admin panel password |

## Admin Dashboard

Access at `/admin` with the admin verification code. Features:
- Per-experiment response counts and user statistics
- Per-system score comparison tables with category breakdowns
- Score distribution histograms

## Tech Stack

- **Backend**: Flask, Pandas, Matplotlib
- **Frontend**: Vanilla JavaScript, Bootstrap 5
- **Storage**: File-based (JSONL for responses, JSON for state)
- **Audio**: librosa (optional, for mel spectrograms), ffmpeg (optional, for V2A)
