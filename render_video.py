"""
=============================================================
  HTML → Video Pipeline  |  1080×1920  |  H.264 / AAC
=============================================================
  Luồng:
    1. Đọc config (config.yaml hoặc CLI args)
    2. Playwright mở Chromium → record WebM
    3. Inject spring-physics scroll
    4. Auto-pause khi gặp media chưa load
    5. WebM → MP4 H.264 (FFmpeg)
    6. Thumbnail tại frame giữa
    7. (Optional) gắn BGM
    8. Log kết quả → dùng với cron-daily
=============================================================
"""

import asyncio
import subprocess
import logging
import sys
import time
import signal
import shutil
from pathlib import Path
from datetime import datetime
from typing import Optional

import yaml
from playwright.async_api import async_playwright, Page, BrowserContext

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ──────────────────────────────────────────
#  Logging
# ──────────────────────────────────────────
LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            LOG_DIR / f"pipeline_{datetime.now():%Y%m%d}.log",
            encoding="utf-8",
            errors="replace",
        ),
    ],
)
log = logging.getLogger("pipeline")


# ──────────────────────────────────────────
#  Config loader
# ──────────────────────────────────────────
DEFAULT_CONFIG = {
    "width": 1080,
    "height": 1920,
    "fps": 60,
    "scroll_duration_ms": 8000,       # tổng thời gian scroll
    "scroll_pause_top_ms": 1500,      # dừng đầu trang
    "scroll_pause_bottom_ms": 2000,   # dừng cuối trang
    "media_wait_ms": 400,             # chờ mỗi lazy-load frame
    "spring_stiffness": 0.08,         # spring: 0.04 mềm ~ 0.15 cứng
    "spring_damping": 0.75,           # spring: 0.6 bouncy ~ 0.9 damped
    "output_dir": "output",
    "html_file": "templates/index.html",
    "bgm_file": None,                 # đường dẫn audio (None = tắt)
    "bgm_volume": 0.3,
    "watermark_text": None,           # "© MyBrand" hoặc None
    "quality_crf": 18,                # H.264 CRF: 18=HQ, 23=default, 28=nhỏ
    "preset": "medium",               # ultrafast/fast/medium/slow
    "max_retries": 3,
}


def load_config(path: str = "config.yaml") -> dict:
    cfg = DEFAULT_CONFIG.copy()
    config_path = Path(path)
    if config_path.exists():
        with open(config_path, encoding="utf-8") as f:
            overrides = yaml.safe_load(f) or {}
        cfg.update(overrides)
        log.info(f"Config loaded from {config_path}")
    else:
        log.warning(f"No config.yaml found → using defaults")
    return cfg


# ──────────────────────────────────────────
#  Spring-physics scroll script (JS)
# ──────────────────────────────────────────
def build_scroll_script(cfg: dict) -> str:
    """
    Spring physics: F = -k*x - d*v
    Mượt và tự nhiên hơn ease-out thuần.
    Tự detect chiều cao trang → scroll hết.
    """
    return f"""
(async () => {{
  const PAUSE_TOP    = {cfg['scroll_pause_top_ms']};
  const PAUSE_BOT    = {cfg['scroll_pause_bottom_ms']};
  const STIFFNESS    = {cfg['spring_stiffness']};
  const DAMPING      = {cfg['spring_damping']};
  const MEDIA_WAIT   = {cfg['media_wait_ms']};
  const FPS          = {cfg['fps']};
  const FRAME_MS     = 1000 / FPS;

  // ── Chờ lazy-load images / videos trong viewport ──
  async function waitForMedia() {{
    const imgs = [...document.querySelectorAll('img[loading="lazy"], img:not([src])')];
    const vids = [...document.querySelectorAll('video[data-src]')];
    [...imgs, ...vids].forEach(el => {{
      if (el.dataset.src) el.src = el.dataset.src;
    }});
    await new Promise(r => setTimeout(r, MEDIA_WAIT));
  }}

  // ── Spring animator ──
  async function springScrollTo(targetY, timeoutMs = 6000) {{
    let pos      = window.scrollY;
    let velocity = 0;
    const start  = performance.now();

    return new Promise(resolve => {{
      function tick() {{
        const now = performance.now();
        if (now - start > timeoutMs) {{ window.scrollTo(0, targetY); resolve(); return; }}

        const dist = targetY - pos;
        if (Math.abs(dist) < 0.5 && Math.abs(velocity) < 0.5) {{
          window.scrollTo(0, targetY); resolve(); return;
        }}

        const force = dist * STIFFNESS;
        velocity = (velocity + force) * DAMPING;
        pos += velocity;
        window.scrollTo(0, pos);
        setTimeout(tick, FRAME_MS);
      }}
      tick();
    }});
  }}

  // ── Main scroll flow ──
  window.scrollTo(0, 0);
  await new Promise(r => setTimeout(r, PAUSE_TOP));
  await waitForMedia();

  const maxY = document.body.scrollHeight - window.innerHeight;

  // Scroll xuống từng đoạn để trigger lazy-load dọc đường
  const steps = 4;
  for (let i = 1; i <= steps; i++) {{
    const target = (maxY / steps) * i;
    await springScrollTo(target, 5000);
    await waitForMedia();
  }}

  await new Promise(r => setTimeout(r, PAUSE_BOT));
  window._scrollDone = true;
}})();
"""


# ──────────────────────────────────────────
#  Playwright recorder
# ──────────────────────────────────────────
async def record_page(cfg: dict, html_path: Path, webm_path: Path) -> bool:
    """Mở Chromium, record WebM, inject scroll script."""
    log.info(f"🎬 Bắt đầu record → {webm_path.name}")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                # Tắt hardware acceleration để tránh render glitch khi record
                "--disable-accelerated-2d-canvas",
                "--disable-accelerated-video-decode",
                # Ổn định FPS khi record
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
            ]
        )

        context: BrowserContext = await browser.new_context(
            viewport={"width": cfg["width"], "height": cfg["height"]},
            record_video_dir=str(webm_path.parent),
            record_video_size={"width": cfg["width"], "height": cfg["height"]},
            device_scale_factor=1,
            color_scheme="light",
        )

        page: Page = await context.new_page()

        # Mở file HTML local
        url = html_path.resolve().as_uri()
        log.info(f"🌐 Loading: {url}")
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        await page.wait_for_function("document.body && document.body.scrollHeight > 0")
        await page.evaluate("() => new Promise(requestAnimationFrame)")

        # Inject & chạy scroll
        scroll_js = build_scroll_script(cfg)
        await page.evaluate(scroll_js)

        # Chờ scroll kết thúc (timeout 30s)
        total_wait = (
            cfg["scroll_duration_ms"]
            + cfg["scroll_pause_top_ms"]
            + cfg["scroll_pause_bottom_ms"]
            + 3000  # buffer
        )
        try:
            await page.wait_for_function(
                "window._scrollDone === true",
                timeout=total_wait,
            )
            log.info("✅ Scroll hoàn tất")
        except Exception:
            log.warning("⚠️  Scroll timeout — vẫn tiếp tục xuất video")

        # Đóng context → flush video
        await context.close()
        await browser.close()

    # Playwright đặt tên file ngẫu nhiên → rename
    recorded = list(webm_path.parent.glob("*.webm"))
    if not recorded:
        log.error("❌ Không tìm thấy file WebM sau khi record")
        return False

    latest = max(recorded, key=lambda p: p.stat().st_mtime)
    if latest != webm_path:
        latest.rename(webm_path)

    log.info(f"💾 WebM đã lưu: {webm_path} ({webm_path.stat().st_size // 1024} KB)")
    return True


# ──────────────────────────────────────────
#  FFmpeg converter
# ──────────────────────────────────────────
def resolve_ffmpeg() -> str:
    """Find a full FFmpeg binary for MP4/H.264 conversion."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg

    try:
        from imageio_ffmpeg import get_ffmpeg_exe

        ffmpeg = get_ffmpeg_exe()
        if ffmpeg and Path(ffmpeg).exists():
            return ffmpeg
    except Exception:
        pass

    raise RuntimeError(
        "ffmpeg không tìm thấy. Hãy cài FFmpeg hoặc chạy: pip install -r requirements.txt"
    )


def check_ffmpeg() -> str:
    ffmpeg = resolve_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if result.returncode != 0 or "libx264" not in result.stdout:
        raise RuntimeError(f"FFmpeg tại {ffmpeg} không hỗ trợ libx264 để xuất MP4")

    log.info(f"FFmpeg OK: {ffmpeg}")
    return ffmpeg


def webm_to_mp4(cfg: dict, webm: Path, mp4: Path, bgm: Optional[Path] = None) -> bool:
    """WebM → MP4 H.264 + optional BGM + optional watermark."""
    log.info(f"🔄 FFmpeg convert: {webm.name} → {mp4.name}")
    ffmpeg = resolve_ffmpeg()

    filters = []
    inputs  = ["-i", str(webm)]

    # BGM
    if bgm and bgm.exists():
        inputs += ["-i", str(bgm)]
        audio_args = [
            "-c:a", "aac",
            "-b:a", "192k",
            "-filter_complex",
            f"[1:a]volume={cfg['bgm_volume']},aloop=loop=-1:size=2e+09[bgm];"
            f"[bgm]atrim=0:{cfg['scroll_duration_ms']/1000+5}[a]",
            "-map", "0:v",
            "-map", "[a]",
            "-shortest",
        ]
    else:
        audio_args = ["-an"]  # không có audio

    # Watermark
    if cfg.get("watermark_text"):
        wm = cfg["watermark_text"].replace("'", "\\'")
        filters.append(
            f"drawtext=text='{wm}':fontcolor=white@0.6:fontsize=36"
            f":x=w-tw-40:y=h-th-40:shadowcolor=black@0.5:shadowx=2:shadowy=2"
        )

    vf_args = (["-vf", ",".join(filters)] if filters else [])

    cmd = [
        ffmpeg, "-y",
        *inputs,
        "-c:v", "libx264",
        "-crf", str(cfg["quality_crf"]),
        "-preset", cfg["preset"],
        "-profile:v", "high",
        "-level",    "4.1",
        "-pix_fmt",  "yuv420p",         # iOS/Android compat
        "-movflags", "+faststart",       # streaming ready
        "-r", str(cfg["fps"]),
        *vf_args,
        *audio_args,
        str(mp4),
    ]

    log.debug("FFmpeg cmd: " + " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        log.error(f"FFmpeg lỗi:\n{result.stderr[-2000:]}")
        return False

    size_mb = mp4.stat().st_size / 1_048_576
    log.info(f"✅ MP4 xuất: {mp4} ({size_mb:.1f} MB)")
    return True


def extract_thumbnail(mp4: Path, thumb: Path, at_second: float = 5.0):
    """Cắt 1 frame làm thumbnail."""
    ffmpeg = resolve_ffmpeg()
    cmd = [
        ffmpeg, "-y",
        "-ss", str(at_second),
        "-i", str(mp4),
        "-vframes", "1",
        "-q:v", "2",
        str(thumb),
    ]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode == 0:
        log.info(f"🖼️  Thumbnail: {thumb}")
    else:
        log.warning("⚠️  Không tạo được thumbnail")


# ──────────────────────────────────────────
#  Health check
# ──────────────────────────────────────────
def health_check(cfg: dict) -> bool:
    ok = True
    html = Path(cfg["html_file"])
    if not html.exists():
        log.error(f"❌ HTML không tồn tại: {html}")
        ok = False
    try:
        check_ffmpeg()
    except RuntimeError as e:
        log.error(str(e))
        ok = False
    return ok


# ──────────────────────────────────────────
#  Main pipeline (với retry)
# ──────────────────────────────────────────
async def run_pipeline(cfg: dict) -> bool:
    ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir  = Path(cfg["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)

    html_path = Path(cfg["html_file"])
    webm_path = out_dir / f"raw_{ts}.webm"
    mp4_path  = out_dir / f"video_{ts}.mp4"
    thumb_path= out_dir / f"thumb_{ts}.jpg"
    bgm_path  = Path(cfg["bgm_file"]) if cfg.get("bgm_file") else None

    for attempt in range(1, cfg["max_retries"] + 1):
        log.info(f"━━━ Attempt {attempt}/{cfg['max_retries']} ━━━")
        try:
            # BƯỚC 2–3: Playwright record + scroll
            ok = await record_page(cfg, html_path, webm_path)
            if not ok:
                raise RuntimeError("Record thất bại")

            # BƯỚC 4: WebM → MP4
            ok = webm_to_mp4(cfg, webm_path, mp4_path, bgm_path)
            if not ok:
                raise RuntimeError("FFmpeg convert thất bại")

            # BƯỚC 5: Thumbnail
            extract_thumbnail(mp4_path, thumb_path)

            # Dọn WebM tạm
            webm_path.unlink(missing_ok=True)

            log.info(f"🎉 Pipeline hoàn tất! Output: {mp4_path}")
            return True

        except Exception as e:
            log.error(f"Attempt {attempt} lỗi: {e}")
            if webm_path.exists():
                webm_path.unlink()
            if attempt < cfg["max_retries"]:
                wait = 5 * attempt
                log.info(f"⏳ Thử lại sau {wait}s...")
                await asyncio.sleep(wait)

    log.error("❌ Tất cả attempts thất bại")
    return False


# ──────────────────────────────────────────
#  Entry point
# ──────────────────────────────────────────
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="HTML → Video 1080x1920 Pipeline")
    parser.add_argument("--config",  default="config.yaml",  help="Đường dẫn config")
    parser.add_argument("--html",    default=None,            help="Override HTML file")
    parser.add_argument("--output",  default=None,            help="Override output dir")
    parser.add_argument("--health",  action="store_true",     help="Chỉ chạy health check")
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.html:   cfg["html_file"]  = args.html
    if args.output: cfg["output_dir"] = args.output

    # BƯỚC 1: Health check
    log.info("🔍 Health check...")
    if not health_check(cfg):
        log.error("Health check thất bại — dừng")
        sys.exit(1)

    if args.health:
        log.info("✅ Health check OK")
        sys.exit(0)

    log.info("🚀 Bắt đầu pipeline")
    t0      = time.time()
    success = asyncio.run(run_pipeline(cfg))
    elapsed = time.time() - t0

    log.info(f"⏱️  Tổng thời gian: {elapsed:.1f}s")
    sys.exit(0 if success else 1)
