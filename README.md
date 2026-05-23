# HTML to Video Pipeline

A small desktop and CLI pipeline for turning scrollable HTML pages into vertical MP4 videos for TikTok, Reels, Shorts, product demos, and social content automation.

The project records a local HTML page with Playwright, performs a smooth spring-style scroll, converts the recording to H.264 MP4 with FFmpeg, and generates a thumbnail automatically.

## Features

- PySide6 desktop UI for visual setup and one-click rendering.
- CLI workflow for automation, cron jobs, and presets.
- 9:16 vertical output by default: 1080x1920 at 60 FPS.
- Smooth spring physics scroll with configurable timing.
- Optional background music and watermark.
- Automatic health check, retry, logs, and thumbnail generation.
- FFmpeg fallback through `imageio-ffmpeg`, useful on Windows.

## Requirements

- Python 3.10 or newer
- Playwright Chromium
- Python packages from `requirements.txt`

Install dependencies:

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

## Quick Start With UI

Run the desktop app:

```bash
python video_ui.py
```

On Windows, you can also double-click or run:

```bat
run_ui.bat
```

In the UI:

1. Choose the HTML file.
2. Choose the output folder.
3. Adjust video size, FPS, quality, scroll timing, BGM, and watermark.
4. Click `Health check`.
5. Click `Render video`.
6. Open the generated video from the output folder.

Generated files use this naming format:

```text
output/video_YYYYMMDD_HHMMSS.mp4
output/thumb_YYYYMMDD_HHMMSS.jpg
```

## CLI Usage

Run a health check:

```bash
python render_video.py --health
```

Render with `config.yaml`:

```bash
python render_video.py
```

Override input and output:

```bash
python render_video.py --html index.html --output output
```

Use another config file:

```bash
python render_video.py --config config_reels.yaml
```

## Creating Your Own Video

Edit `index.html` or point the UI/config to another HTML file. The renderer captures the page at the configured viewport size, scrolls from top to bottom, and exports the recording as MP4.

Common config keys:

| Key | Description |
| --- | --- |
| `html_file` | HTML file to render |
| `output_dir` | Folder for MP4 and thumbnail output |
| `width`, `height` | Video resolution |
| `fps` | Output frame rate |
| `scroll_duration_ms` | Main scroll duration |
| `scroll_pause_top_ms` | Hold time before scrolling |
| `scroll_pause_bottom_ms` | Hold time at the bottom |
| `spring_stiffness` | Scroll responsiveness |
| `spring_damping` | Scroll smoothing |
| `quality_crf` | MP4 quality, lower is better and larger |
| `preset` | FFmpeg speed/quality preset |
| `bgm_file` | Optional audio file |
| `watermark_text` | Optional watermark text |

## Project Structure

```text
.
+-- render_video.py      # Main Playwright + FFmpeg pipeline
+-- video_ui.py          # PySide6 desktop control panel
+-- run_ui.bat           # Windows launcher for the UI
+-- config.yaml          # Default render configuration
+-- index.html           # Demo HTML template
+-- requirements.txt     # Python dependencies
+-- setup_cron.sh        # Optional Linux cron helper
+-- output/              # Generated videos, ignored by Git
`-- logs/                # Runtime logs, ignored by Git
```

## Git Notes

The repository is set up to ignore generated output, logs, virtual environments, Python caches, and local-only config files. Keep `config.yaml` tracked as the default sample config. Put machine-specific overrides in `config.local.yaml`.

Suggested first commit:

```bash
git init
git add .
git commit -m "Initial HTML to video pipeline"
```

## Troubleshooting

If Chromium is missing:

```bash
python -m playwright install chromium
```

If the UI does not open:

```bash
pip install -r requirements.txt
python video_ui.py
```

If rendering fails, run:

```bash
python render_video.py --health
```

Then check the newest file in `logs/`.
