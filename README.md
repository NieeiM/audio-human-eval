# Audio Human Eval

A web-based platform for conducting subjective audio quality evaluations. Participants rate audio samples from multiple systems using configurable metrics (e.g., MOS, OVL, REL) on a 1-5 scale.

基于 Web 的音频主观质量评测平台。参与者使用可配置的评测指标（如 MOS、OVL、REL）对多个系统生成的音频样本进行 1-5 分评分。

## Features / 功能特性

- **Configuration-driven experiments / 配置驱动的实验** - Define experiments via YAML/JSON, no code changes needed / 通过 YAML/JSON 定义实验，无需修改代码
- **Two experiment modes / 两种实验模式** - Simple mode (all users do the same questions) and subject pool mode (per-participant question sets) / 简单模式（所有用户做同一套题）和被试池模式（每人分配不同题库）
- **Blind evaluation / 盲评** - System identities are randomized and anonymized per participant / 系统身份按参与者随机匿名化
- **Persistent participant identity / 持久化参与者身份** - Participants enter their assigned ID; progress survives session loss / 参与者输入分配的 ID，进度在 session 丢失后仍可恢复
- **Real-time per-question recording / 逐题实时记录** - Each answer is immediately persisted to JSONL / 每道题的答案立即写入 JSONL 文件
- **Resume capability / 断点续答** - Participants can close the browser and resume later by re-entering their ID / 参与者可关闭浏览器，之后重新输入 ID 继续答题
- **Bilingual UI / 双语界面** - Chinese/English interface switching / 中英文界面切换
- **Admin dashboard / 管理面板** - Real-time statistics, per-system score reports, distribution charts / 实时统计、系统间评分对比、分数分布图
- **Mel spectrogram visualization / 梅尔频谱图可视化** and **V2A composite video / 视频转音频合成视频** support

## Quick Start / 快速开始

```bash
# Install dependencies / 安装依赖
pip install -r requirements.txt

# Generate demo audio (optional - already included) / 生成演示音频（可选，已包含）
python scripts/generate_demo_audio.py

# Run the server / 启动服务器
python run.py
```

访问 `http://localhost:8080` 查看演示实验。

## Usage Flow / 使用流程

1. Select an experiment on the welcome page / 在欢迎页选择一个实验
2. Enter your assigned Participant ID (e.g., `test001`) / 输入主试分配的参与者 ID（如 `test001`）
3. If you have previous progress, choose to resume or restart / 如有之前的进度，选择继续或重新开始
4. Rate each audio sample using the sliders / 使用滑块为每个音频样本评分
5. Answers are saved automatically and recorded per-question / 答案自动保存，逐题记录

## Adding a New Experiment / 添加新实验

在 `experiments/` 下创建目录：

### Simple mode / 简单模式（所有参与者做同一套题）

```
experiments/my_experiment/
  manifest.yaml          # 题目定义
  metric_definition.json # 评分指标定义（1-5 分）
  task_definition.json   # 任务类型描述
  audio/                 # manifest 中引用的音频文件
```

### Subject pool mode / 被试池模式（每人一套题）

```
experiments/my_experiment/
  experiment_config.json   # 被试池配置
  metric_definition.json
  task_definition.json
  manifest/                # 每个被试的 JSONL 文件（sub001.jsonl 等）
  data/                    # 音频文件
```

参考 `experiments/demo_experiment/` 的完整示例。

## Configuration / 配置

`config.py` 中的关键设置：

| 设置项 | 默认值 | 说明 |
|--------|--------|------|
| `SECRET_KEY` | 环境变量或回退值 | Flask session 签名密钥 |
| `PERMANENT_SESSION_LIFETIME` | 24 小时 | Session cookie 有效期 |
| `EXPERIMENTS_DIR` | `experiments` | 实验数据根目录 |
| `ADMIN_VERIFICATION_CODE` | `admin2024` | 管理面板密码 |

## Admin Dashboard / 管理面板

访问 `/admin`，输入管理验证码登录。功能包括：
- Per-experiment response counts and user statistics / 每个实验的回答数量和用户统计
- Per-system score comparison tables with category breakdowns / 系统间评分对比表（含分类细分）
- Score distribution histograms / 分数分布直方图

## Tech Stack / 技术栈

- **Backend / 后端**: Flask, Pandas, Matplotlib
- **Frontend / 前端**: Vanilla JavaScript, Bootstrap 5
- **Storage / 存储**: File-based (JSONL for responses, JSON for state) / 基于文件（JSONL 存储回答，JSON 存储状态）
- **Audio / 音频**: librosa (optional, for mel spectrograms / 可选，用于梅尔频谱图), ffmpeg (optional, for V2A / 可选，用于视频转音频)
