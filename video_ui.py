import os
import sys
from pathlib import Path

import yaml
from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QProgressBar,
    QSizePolicy,
    QSpinBox,
    QDoubleSpinBox,
    QVBoxLayout,
    QWidget,
)


BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.yaml"

DEFAULT_CONFIG = {
    "width": 1080,
    "height": 1920,
    "fps": 60,
    "scroll_pause_top_ms": 1500,
    "scroll_pause_bottom_ms": 2000,
    "scroll_duration_ms": 8000,
    "media_wait_ms": 400,
    "spring_stiffness": 0.07,
    "spring_damping": 0.78,
    "html_file": "index.html",
    "output_dir": "output",
    "bgm_file": None,
    "bgm_volume": 0.25,
    "watermark_text": None,
    "quality_crf": 18,
    "preset": "medium",
    "max_retries": 3,
}


class VideoPipelineUI(QMainWindow):
    def __init__(self):
        super().__init__()
        self.process = None
        self.last_video_path = None

        self.setWindowTitle("HTML to Video Pipeline")
        self.resize(1120, 760)

        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(18, 18, 18, 18)
        main.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("HTML to Video Pipeline")
        title.setObjectName("title")
        self.status_label = QLabel("Ready")
        self.status_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header.addWidget(title)
        header.addWidget(self.status_label, 1)
        main.addLayout(header)

        content = QHBoxLayout()
        content.setSpacing(14)
        main.addLayout(content, 1)

        left = QVBoxLayout()
        left.setSpacing(12)
        content.addLayout(left, 0)

        right = QVBoxLayout()
        right.setSpacing(12)
        content.addLayout(right, 1)

        left.addWidget(self._build_source_group())
        left.addWidget(self._build_video_group())
        left.addWidget(self._build_scroll_group())
        left.addWidget(self._build_audio_group())
        left.addStretch(1)

        right.addWidget(self._build_actions_group())
        right.addWidget(self._build_log_group(), 1)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        main.addWidget(self.progress)

        self._apply_style()
        self.load_config()

    def _build_source_group(self):
        group = QGroupBox("Source and output")
        layout = QGridLayout(group)
        layout.setColumnStretch(1, 1)

        self.html_edit = QLineEdit()
        self.html_edit.setPlaceholderText("index.html")
        browse_html = QPushButton("Browse")
        browse_html.clicked.connect(self.browse_html)
        preview_html = QPushButton("Preview")
        preview_html.clicked.connect(self.preview_html)

        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("output")
        browse_output = QPushButton("Browse")
        browse_output.clicked.connect(self.browse_output)
        open_output = QPushButton("Open")
        open_output.clicked.connect(self.open_output_dir)

        layout.addWidget(QLabel("HTML"), 0, 0)
        layout.addWidget(self.html_edit, 0, 1)
        layout.addWidget(browse_html, 0, 2)
        layout.addWidget(preview_html, 0, 3)
        layout.addWidget(QLabel("Output"), 1, 0)
        layout.addWidget(self.output_edit, 1, 1)
        layout.addWidget(browse_output, 1, 2)
        layout.addWidget(open_output, 1, 3)
        return group

    def _build_video_group(self):
        group = QGroupBox("Video")
        layout = QFormLayout(group)
        layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.width_spin = self._spin(240, 4320, 1080, 10)
        self.height_spin = self._spin(240, 7680, 1920, 10)
        self.fps_spin = self._spin(10, 120, 60, 1)
        self.crf_spin = self._spin(10, 40, 18, 1)
        self.preset_combo = QComboBox()
        self.preset_combo.addItems(["ultrafast", "fast", "medium", "slow", "veryslow"])

        layout.addRow("Width", self.width_spin)
        layout.addRow("Height", self.height_spin)
        layout.addRow("FPS", self.fps_spin)
        layout.addRow("CRF quality", self.crf_spin)
        layout.addRow("Preset", self.preset_combo)
        return group

    def _build_scroll_group(self):
        group = QGroupBox("Scroll")
        layout = QFormLayout(group)
        layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.pause_top_spin = self._spin(0, 30000, 1500, 100)
        self.scroll_duration_spin = self._spin(1000, 120000, 8000, 500)
        self.pause_bottom_spin = self._spin(0, 30000, 2000, 100)
        self.media_wait_spin = self._spin(0, 10000, 400, 50)
        self.stiffness_spin = self._double_spin(0.01, 0.3, 0.07, 0.01, 3)
        self.damping_spin = self._double_spin(0.1, 0.98, 0.78, 0.01, 3)
        self.retry_spin = self._spin(1, 10, 3, 1)

        layout.addRow("Top pause ms", self.pause_top_spin)
        layout.addRow("Scroll ms", self.scroll_duration_spin)
        layout.addRow("Bottom pause ms", self.pause_bottom_spin)
        layout.addRow("Media wait ms", self.media_wait_spin)
        layout.addRow("Spring stiffness", self.stiffness_spin)
        layout.addRow("Spring damping", self.damping_spin)
        layout.addRow("Retries", self.retry_spin)
        return group

    def _build_audio_group(self):
        group = QGroupBox("Audio and brand")
        layout = QGridLayout(group)
        layout.setColumnStretch(1, 1)

        self.bgm_enabled = QCheckBox("Use BGM")
        self.bgm_edit = QLineEdit()
        self.bgm_edit.setPlaceholderText("assets/background.mp3")
        browse_bgm = QPushButton("Browse")
        browse_bgm.clicked.connect(self.browse_bgm)
        self.bgm_volume_spin = self._double_spin(0.0, 1.0, 0.25, 0.05, 2)

        self.watermark_enabled = QCheckBox("Use watermark")
        self.watermark_edit = QLineEdit()
        self.watermark_edit.setPlaceholderText("MyBrand 2026")

        layout.addWidget(self.bgm_enabled, 0, 0)
        layout.addWidget(self.bgm_edit, 0, 1)
        layout.addWidget(browse_bgm, 0, 2)
        layout.addWidget(QLabel("Volume"), 1, 0)
        layout.addWidget(self.bgm_volume_spin, 1, 1)
        layout.addWidget(self.watermark_enabled, 2, 0)
        layout.addWidget(self.watermark_edit, 2, 1, 1, 2)
        return group

    def _build_actions_group(self):
        group = QGroupBox("Run")
        layout = QVBoxLayout(group)

        row = QHBoxLayout()
        self.health_button = QPushButton("Health check")
        self.save_button = QPushButton("Save config")
        self.render_button = QPushButton("Render video")
        self.stop_button = QPushButton("Stop")
        self.open_last_button = QPushButton("Open last video")

        self.health_button.clicked.connect(lambda: self.run_command(health=True))
        self.save_button.clicked.connect(self.save_config)
        self.render_button.clicked.connect(lambda: self.run_command(health=False))
        self.stop_button.clicked.connect(self.stop_process)
        self.open_last_button.clicked.connect(self.open_last_video)

        self.stop_button.setEnabled(False)
        self.open_last_button.setEnabled(False)
        self.render_button.setDefault(True)

        row.addWidget(self.health_button)
        row.addWidget(self.save_button)
        row.addWidget(self.render_button)
        row.addWidget(self.stop_button)
        row.addWidget(self.open_last_button)
        layout.addLayout(row)

        self.config_label = QLabel(f"Config: {CONFIG_PATH}")
        self.config_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.config_label)
        return group

    def _build_log_group(self):
        group = QGroupBox("Log")
        layout = QVBoxLayout(group)
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.log_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(self.log_box)
        return group

    def _spin(self, minimum, maximum, value, step):
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        spin.setSingleStep(step)
        return spin

    def _double_spin(self, minimum, maximum, value, step, decimals):
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        spin.setSingleStep(step)
        spin.setDecimals(decimals)
        return spin

    def _apply_style(self):
        self.setStyleSheet(
            """
            QMainWindow, QWidget {
                background: #f6f7f8;
                color: #151719;
                font-family: Segoe UI, Arial, sans-serif;
                font-size: 13px;
            }
            QLabel#title {
                font-size: 22px;
                font-weight: 700;
            }
            QGroupBox {
                background: #ffffff;
                border: 1px solid #d9dde1;
                border-radius: 8px;
                margin-top: 12px;
                padding: 12px;
                font-weight: 600;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }
            QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {
                background: #ffffff;
                border: 1px solid #cfd5dc;
                border-radius: 6px;
                padding: 7px;
                selection-background-color: #2f6fed;
            }
            QPushButton {
                background: #20242a;
                color: #ffffff;
                border: 0;
                border-radius: 6px;
                padding: 8px 12px;
                font-weight: 600;
            }
            QPushButton:hover { background: #2c333b; }
            QPushButton:disabled { background: #a9b0b8; }
            QProgressBar {
                border: 1px solid #d9dde1;
                border-radius: 6px;
                height: 10px;
                text-align: center;
                background: #ffffff;
            }
            QProgressBar::chunk {
                background: #2f6fed;
                border-radius: 6px;
            }
            """
        )

    def load_config(self):
        cfg = DEFAULT_CONFIG.copy()
        if CONFIG_PATH.exists():
            try:
                with open(CONFIG_PATH, encoding="utf-8") as f:
                    cfg.update(yaml.safe_load(f) or {})
            except Exception as exc:
                QMessageBox.warning(self, "Config error", f"Cannot read config.yaml:\n{exc}")

        self.html_edit.setText(str(cfg.get("html_file") or "index.html"))
        self.output_edit.setText(str(cfg.get("output_dir") or "output"))
        self.width_spin.setValue(int(cfg.get("width", 1080)))
        self.height_spin.setValue(int(cfg.get("height", 1920)))
        self.fps_spin.setValue(int(cfg.get("fps", 60)))
        self.crf_spin.setValue(int(cfg.get("quality_crf", 18)))
        self.preset_combo.setCurrentText(str(cfg.get("preset", "medium")))
        self.pause_top_spin.setValue(int(cfg.get("scroll_pause_top_ms", 1500)))
        self.scroll_duration_spin.setValue(int(cfg.get("scroll_duration_ms", 8000)))
        self.pause_bottom_spin.setValue(int(cfg.get("scroll_pause_bottom_ms", 2000)))
        self.media_wait_spin.setValue(int(cfg.get("media_wait_ms", 400)))
        self.stiffness_spin.setValue(float(cfg.get("spring_stiffness", 0.07)))
        self.damping_spin.setValue(float(cfg.get("spring_damping", 0.78)))
        self.retry_spin.setValue(int(cfg.get("max_retries", 3)))

        bgm = cfg.get("bgm_file")
        self.bgm_enabled.setChecked(bool(bgm))
        self.bgm_edit.setText(str(bgm or ""))
        self.bgm_volume_spin.setValue(float(cfg.get("bgm_volume", 0.25)))

        watermark = cfg.get("watermark_text")
        self.watermark_enabled.setChecked(bool(watermark))
        self.watermark_edit.setText(str(watermark or ""))

    def collect_config(self):
        bgm_file = self.bgm_edit.text().strip() if self.bgm_enabled.isChecked() else None
        watermark = (
            self.watermark_edit.text().strip()
            if self.watermark_enabled.isChecked()
            else None
        )
        return {
            "width": self.width_spin.value(),
            "height": self.height_spin.value(),
            "fps": self.fps_spin.value(),
            "scroll_pause_top_ms": self.pause_top_spin.value(),
            "scroll_pause_bottom_ms": self.pause_bottom_spin.value(),
            "scroll_duration_ms": self.scroll_duration_spin.value(),
            "media_wait_ms": self.media_wait_spin.value(),
            "spring_stiffness": self.stiffness_spin.value(),
            "spring_damping": self.damping_spin.value(),
            "html_file": self.html_edit.text().strip() or "index.html",
            "output_dir": self.output_edit.text().strip() or "output",
            "bgm_file": bgm_file,
            "bgm_volume": self.bgm_volume_spin.value(),
            "watermark_text": watermark,
            "quality_crf": self.crf_spin.value(),
            "preset": self.preset_combo.currentText(),
            "max_retries": self.retry_spin.value(),
        }

    def save_config(self):
        cfg = self.collect_config()
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
        except Exception as exc:
            QMessageBox.critical(self, "Save failed", f"Cannot save config.yaml:\n{exc}")
            return False

        self.append_log(f"Saved config: {CONFIG_PATH}\n")
        return True

    def run_command(self, health=False):
        if self.process is not None:
            return
        if not self.save_config():
            return

        self.log_box.clear()
        self.progress.setRange(0, 0)
        self.status_label.setText("Running health check" if health else "Rendering video")
        self.last_video_path = self.find_latest_video()

        args = ["render_video.py", "--config", str(CONFIG_PATH)]
        if health:
            args.append("--health")

        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(BASE_DIR))
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        self.process.setProcessEnvironment(env)
        self.process.readyReadStandardOutput.connect(self.read_stdout)
        self.process.readyReadStandardError.connect(self.read_stderr)
        self.process.finished.connect(self.process_finished)
        self.process.start(sys.executable, args)
        self.set_running(True)

    def stop_process(self):
        if self.process is None:
            return
        self.append_log("\nStopping process...\n")
        self.process.kill()

    def set_running(self, running):
        self.health_button.setEnabled(not running)
        self.save_button.setEnabled(not running)
        self.render_button.setEnabled(not running)
        self.stop_button.setEnabled(running)

    def read_stdout(self):
        if self.process:
            self.append_log(bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace"))

    def read_stderr(self):
        if self.process:
            self.append_log(bytes(self.process.readAllStandardError()).decode("utf-8", "replace"))

    def process_finished(self, exit_code, exit_status):
        is_success = exit_code == 0 and exit_status == QProcess.NormalExit
        self.progress.setRange(0, 1)
        self.progress.setValue(1 if is_success else 0)
        self.set_running(False)

        new_video = self.find_latest_video()
        if new_video and new_video != self.last_video_path:
            self.last_video_path = new_video
            self.open_last_button.setEnabled(True)
            self.status_label.setText(f"Done: {new_video.name}")
        else:
            self.status_label.setText("Done" if is_success else "Failed")

        self.append_log(f"\nProcess finished with exit code {exit_code}\n")
        self.process.deleteLater()
        self.process = None

    def append_log(self, text):
        self.log_box.moveCursor(QTextCursor.End)
        self.log_box.insertPlainText(text)
        self.log_box.moveCursor(QTextCursor.End)

    def browse_html(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose HTML",
            str(BASE_DIR),
            "HTML files (*.html *.htm);;All files (*.*)",
        )
        if path:
            self.html_edit.setText(self.to_display_path(path))

    def browse_output(self):
        path = QFileDialog.getExistingDirectory(self, "Choose output folder", str(BASE_DIR))
        if path:
            self.output_edit.setText(self.to_display_path(path))

    def browse_bgm(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose audio",
            str(BASE_DIR),
            "Audio files (*.mp3 *.m4a *.wav *.aac *.ogg);;All files (*.*)",
        )
        if path:
            self.bgm_edit.setText(self.to_display_path(path))
            self.bgm_enabled.setChecked(True)

    def to_display_path(self, path):
        path_obj = Path(path)
        try:
            return str(path_obj.resolve().relative_to(BASE_DIR))
        except ValueError:
            return str(path_obj)

    def resolve_user_path(self, text):
        path = Path(text.strip())
        if not path.is_absolute():
            path = BASE_DIR / path
        return path

    def preview_html(self):
        path = self.resolve_user_path(self.html_edit.text() or "index.html")
        if not path.exists():
            QMessageBox.warning(self, "Missing file", f"HTML does not exist:\n{path}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_output_dir(self):
        path = self.resolve_user_path(self.output_edit.text() or "output")
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_last_video(self):
        video = self.last_video_path or self.find_latest_video()
        if not video:
            QMessageBox.information(self, "No video", "No rendered video found yet.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(video)))

    def find_latest_video(self):
        out_dir = self.resolve_user_path(self.output_edit.text() or "output")
        if not out_dir.exists():
            return None
        videos = sorted(out_dir.glob("video_*.mp4"), key=lambda p: p.stat().st_mtime)
        return videos[-1] if videos else None

    def closeEvent(self, event):
        if self.process is not None:
            self.process.kill()
        super().closeEvent(event)


def main():
    os.chdir(BASE_DIR)
    app = QApplication(sys.argv)
    window = VideoPipelineUI()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
