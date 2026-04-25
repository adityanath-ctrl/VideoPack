import sys
import re
import io
import subprocess
import traceback
from pathlib import Path
from PyQt6.QtWidgets import (
    QApplication, QWidget, QPushButton, QLabel,
    QVBoxLayout, QHBoxLayout, QFileDialog, QTextEdit,
    QProgressBar, QGraphicsDropShadowEffect, QFrame,
    QDialog, QSizePolicy
)
from PyQt6.QtCore import (
    QThread, pyqtSignal, Qt, QPropertyAnimation, QTimer
)
from PyQt6.QtGui import (
    QColor, QPainter, QLinearGradient, QBrush, QRadialGradient
)

import engine.videopack as _vp
from engine.videopack import FFmpegContext, FFMPEG_BIN, FFPROBE_BIN
from engine.videopack import (
    get_duration, write_metadata, create_dirs,
    create_thumbnail, build_ffmpeg_command,
    zip_folder, delete_folder
)


class Worker(QThread):
    log      = pyqtSignal(str)
    progress = pyqtSignal(int)   # 0-100 per file
    finished = pyqtSignal()

    def __init__(self, files, output_dir):
        super().__init__()
        self.files      = files
        self.output_dir = output_dir

    # redirect print() inside the engine to our signal
    def _print(self, *args, **kwargs):
        buf = io.StringIO()
        print(*args, file=buf, **kwargs)
        self.log.emit(buf.getvalue().rstrip())

    def _run_ffmpeg(self, cmd, duration_secs):
        """Run an FFmpeg command, emitting progress 0-100 via stderr parsing."""
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
            encoding="utf-8",
            errors="replace",
        )
        for line in proc.stdout:
            m = re.search(r"time=(\d+):(\d+):([\d.]+)", line)
            if m and duration_secs > 0:
                h, mn, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
                elapsed = h * 3600 + mn * 60 + s
                pct = min(int(elapsed / duration_secs * 100), 100)
                self.progress.emit(pct)
        proc.wait()
        return proc.returncode

    def run(self):
        _vp.print = self._print

        try:
            self.log.emit("Detecting encoder …")
            ctx = FFmpegContext(self.files, self.output_dir)

            self.log.emit("⚙️  Configuration:")
            self.log.emit(f"   Encoder : {ctx.encoder}")
            self.log.emit(f"   FFmpeg  : {FFMPEG_BIN}")
            self.log.emit(f"   FFprobe : {FFPROBE_BIN}\n")
            self.log.emit("🚀 Starting processing …\n")

            total = len(self.files)
            for i, input_file in enumerate(ctx.files):
                name = Path(input_file).stem
                out_dir = ctx.output_dir / name

                self.log.emit(f"── File {i+1}/{total}: {name}")
                self.progress.emit(0)

                create_dirs(out_dir)

                self.log.emit("   Creating thumbnail …")
                create_thumbnail(input_file, out_dir)

                duration = get_duration(input_file)
                write_metadata(out_dir, duration)
                self.log.emit(f"   Duration : {duration:.1f}s")

                self.log.emit("   Encoding …")
                cmd = build_ffmpeg_command(ctx, input_file, out_dir)
                rc  = self._run_ffmpeg(cmd, duration)

                if rc != 0:
                    self.log.emit(f"   ⚠  FFmpeg exited with code {rc}")
                else:
                    self.progress.emit(100)

                self.log.emit("   Zipping …")
                zip_folder(out_dir)
                delete_folder(out_dir)

                self.log.emit(f"   ✅ Done: {name}.zip\n")

            self.log.emit("✅ All files processed.")

        except Exception as e:
            self.log.emit(f"❌ Error: {e}")
            self.log.emit(traceback.format_exc())
        finally:
            _vp.print = print   # restore

        self.finished.emit()


# ── Toast notification ─────────────────────────────────────────────────────────
class Toast(QWidget):
    def __init__(self, parent, message, ok=True):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.SubWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)

        dot = QLabel("●")
        dot_color = "rgba(255,255,255,0.7)" if ok else "rgba(255,255,255,0.3)"
        dot.setStyleSheet(f"color:{dot_color}; font-size:7px; background:transparent;")
        lay.addWidget(dot)

        lbl = QLabel(message)
        lbl.setStyleSheet("color:rgba(255,255,255,0.55); font-size:12px; background:transparent;")
        lay.addWidget(lbl)

        self.setStyleSheet("""
            QWidget {
                background: rgba(24,24,27,0.97);
                border: 1px solid rgba(255,255,255,0.08);
                border-radius: 10px;
            }
        """)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(20)
        shadow.setColor(QColor(0, 0, 0, 150))
        shadow.setOffset(0, 5)
        self.setGraphicsEffect(shadow)

        self.adjustSize()
        self.setFixedWidth(270)
        pr = parent.rect()
        self.move(pr.width() - self.width() - 16, pr.height() - self.height() - 16)
        self.show()
        QTimer.singleShot(2600, self._out)

    def _out(self):
        a = QPropertyAnimation(self, b"windowOpacity")
        a.setDuration(350)
        a.setStartValue(1.0)
        a.setEndValue(0.0)
        a.finished.connect(self.deleteLater)
        a.start()
        self._a = a


# ── Confirm dialog ─────────────────────────────────────────────────────────────
class ConfirmDialog(QDialog):
    def __init__(self, parent, n_files):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedSize(360, 176)

        card = QFrame(self)
        card.setGeometry(0, 0, 360, 176)
        card.setObjectName("dlgCard")

        lay = QVBoxLayout(card)
        lay.setContentsMargins(26, 22, 26, 20)
        lay.setSpacing(8)

        t = QLabel("Begin conversion?")
        t.setStyleSheet("color:rgba(255,255,255,0.82); font-size:15px; font-weight:600; background:transparent;")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)

        s = QLabel(f"{n_files} file{'s' if n_files != 1 else ''} will be processed.")
        s.setStyleSheet("color:rgba(255,255,255,0.28); font-size:12px; background:transparent;")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(s)

        lay.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)

        cancel = QPushButton("Cancel")
        cancel.setObjectName("dlgCancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)

        ok = QPushButton("Convert")
        ok.setObjectName("dlgOk")
        ok.clicked.connect(self.accept)
        row.addWidget(ok)

        lay.addLayout(row)

        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(40)
        shadow.setColor(QColor(0, 0, 0, 200))
        shadow.setOffset(0, 10)
        card.setGraphicsEffect(shadow)

        card.setStyleSheet("""
            QFrame#dlgCard {
                background: rgba(20,20,23,0.98);
                border: 1px solid rgba(255,255,255,0.09);
                border-radius: 14px;
            }
            QPushButton#dlgCancel {
                background: transparent;
                color: rgba(255,255,255,0.30);
                border: 1px solid rgba(255,255,255,0.08);
                border-radius: 8px;
                padding: 9px 0;
                font-size: 12px;
            }
            QPushButton#dlgCancel:hover {
                background: rgba(255,255,255,0.05);
                color: rgba(255,255,255,0.55);
            }
            QPushButton#dlgOk {
                background: rgba(255,255,255,0.08);
                color: rgba(255,255,255,0.80);
                border: 1px solid rgba(255,255,255,0.14);
                border-radius: 8px;
                padding: 9px 0;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton#dlgOk:hover {
                background: rgba(255,255,255,0.13);
                color: rgba(255,255,255,1.0);
            }
        """)



class Divider(QFrame):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(1)
        self.setStyleSheet("background:rgba(255,255,255,0.055); border:none;")



class App(QWidget):
    def __init__(self):
        super().__init__()
        self.files      = []
        self.output_dir = None
        self._drag_pos  = None
        self._build()
        self._style()

    def _build(self):
        self.setWindowTitle("VideoPack")
        self.setMinimumSize(500, 640)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)

        self.shell = QFrame(self)
        self.shell.setObjectName("shell")
        sl = QVBoxLayout(self.shell)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)

        # Title bar
        tb = QFrame(self.shell)
        tb.setObjectName("titleBar")
        tb.setFixedHeight(50)
        tbl = QHBoxLayout(tb)
        tbl.setContentsMargins(20, 0, 12, 0)

        logo = QLabel("VIDEOPACK")
        logo.setObjectName("logo")
        tbl.addWidget(logo)
        tbl.addStretch()

        for char, slot in [("−", self.showMinimized), ("×", self.close)]:
            b = QPushButton(char)
            b.setObjectName("wbtn")
            b.setFixedSize(28, 28)
            b.clicked.connect(slot)
            tbl.addWidget(b)

        sl.addWidget(tb)
        tb.mousePressEvent = self._dp
        tb.mouseMoveEvent  = self._dm

        # Body
        body = QVBoxLayout()
        body.setContentsMargins(22, 20, 22, 22)
        body.setSpacing(0)

        tag = QLabel("GPU-accelerated video encoding")
        tag.setObjectName("tag")
        body.addWidget(tag)
        body.addSpacing(18)

        # Drop zone
        self.drop = QFrame(self.shell)
        self.drop.setObjectName("drop")
        self.drop.setFixedHeight(100)
        self.drop.setCursor(Qt.CursorShape.PointingHandCursor)
        dl = QVBoxLayout(self.drop)
        dl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dl.setSpacing(5)

        arrow = QLabel("↑")
        arrow.setObjectName("arrow")
        arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dl.addWidget(arrow)

        self.drop_hint = QLabel("Click to select video files")
        self.drop_hint.setObjectName("dropHint")
        self.drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dl.addWidget(self.drop_hint)

        body.addWidget(self.drop)
        self.drop.mousePressEvent = lambda e: self.select_file()
        body.addSpacing(12)

        # File / folder buttons
        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_file = QPushButton("Select Files")
        self.btn_file.setObjectName("ghostBtn")
        self.btn_file.clicked.connect(self.select_file)
        row.addWidget(self.btn_file)

        self.btn_out = QPushButton("Output Folder")
        self.btn_out.setObjectName("ghostBtn")
        self.btn_out.clicked.connect(self.select_folder)
        row.addWidget(self.btn_out)
        body.addLayout(row)
        body.addSpacing(12)

        # Status strip
        sf = QFrame(self.shell)
        sf.setObjectName("statusFrame")
        sfl = QVBoxLayout(sf)
        sfl.setContentsMargins(14, 11, 14, 11)
        sfl.setSpacing(7)

        sr = QHBoxLayout()
        self.lbl_files = QLabel("No files selected")
        self.lbl_files.setObjectName("statusMain")
        sr.addWidget(self.lbl_files)
        sr.addStretch()
        self.lbl_out = QLabel("No output folder")
        self.lbl_out.setObjectName("statusSub")
        sr.addWidget(self.lbl_out)
        sfl.addLayout(sr)

        self.progress = QProgressBar()
        self.progress.setObjectName("bar")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        self.progress.hide()
        sfl.addWidget(self.progress)

        body.addWidget(sf)
        body.addSpacing(12)
        body.addWidget(Divider())
        body.addSpacing(12)

        # Run button
        self.btn_run = QPushButton("Start Conversion")
        self.btn_run.setObjectName("runBtn")
        self.btn_run.setFixedHeight(44)
        self.btn_run.clicked.connect(self.run_process)
        body.addWidget(self.btn_run)
        body.addSpacing(16)

        # Console
        chdr = QLabel("OUTPUT")
        chdr.setObjectName("conHdr")
        body.addWidget(chdr)
        body.addSpacing(6)

        self.logs = QTextEdit()
        self.logs.setObjectName("console")
        self.logs.setReadOnly(True)
        self.logs.setPlaceholderText("Waiting …")
        body.addWidget(self.logs)

        sl.addLayout(body)
        root.addWidget(self.shell)

        sh = QGraphicsDropShadowEffect(self.shell)
        sh.setBlurRadius(48)
        sh.setColor(QColor(0, 0, 0, 190))
        sh.setOffset(0, 12)
        self.shell.setGraphicsEffect(sh)

    def _style(self):
        self.setStyleSheet("""
* { font-family: 'Segoe UI', 'SF Pro Text', 'Helvetica Neue', sans-serif; }

QFrame#shell {
    background: rgba(17,17,20,0.97);
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 16px;
}

QFrame#titleBar {
    background: transparent;
    border-bottom: 1px solid rgba(255,255,255,0.055);
    border-top-left-radius: 16px;
    border-top-right-radius: 16px;
}
QLabel#logo {
    color: rgba(255,255,255,0.75);
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 3.5px;
    background: transparent;
}
QPushButton#wbtn {
    background: transparent;
    color: rgba(255,255,255,0.20);
    border: none;
    border-radius: 6px;
    font-size: 15px;
}
QPushButton#wbtn:hover {
    background: rgba(255,255,255,0.07);
    color: rgba(255,255,255,0.60);
}

QLabel#tag {
    color: rgba(255,255,255,0.18);
    font-size: 11px;
    letter-spacing: 0.5px;
    background: transparent;
}

QFrame#drop {
    background: rgba(255,255,255,0.025);
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 11px;
}
QFrame#drop:hover {
    background: rgba(255,255,255,0.045);
    border-color: rgba(255,255,255,0.13);
}
QLabel#arrow {
    color: rgba(255,255,255,0.22);
    font-size: 26px;
    background: transparent;
}
QLabel#dropHint {
    color: rgba(255,255,255,0.26);
    font-size: 12px;
    background: transparent;
}

QPushButton#ghostBtn {
    background: rgba(255,255,255,0.04);
    color: rgba(255,255,255,0.45);
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 9px;
    padding: 9px 0;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#ghostBtn:hover {
    background: rgba(255,255,255,0.08);
    color: rgba(255,255,255,0.78);
    border-color: rgba(255,255,255,0.14);
}

QFrame#statusFrame {
    background: rgba(255,255,255,0.025);
    border: 1px solid rgba(255,255,255,0.055);
    border-radius: 9px;
}
QLabel#statusMain {
    color: rgba(255,255,255,0.45);
    font-size: 12px;
    background: transparent;
}
QLabel#statusSub {
    color: rgba(255,255,255,0.20);
    font-size: 11px;
    background: transparent;
}

QProgressBar#bar {
    background: rgba(255,255,255,0.06);
    border: none;
    border-radius: 1px;
}
QProgressBar#bar::chunk {
    background: rgba(255,255,255,0.38);
    border-radius: 1px;
}

QPushButton#runBtn {
    background: rgba(255,255,255,0.07);
    color: rgba(255,255,255,0.72);
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 10px;
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 0.3px;
}
QPushButton#runBtn:hover {
    background: rgba(255,255,255,0.12);
    color: rgba(255,255,255,0.95);
    border-color: rgba(255,255,255,0.22);
}
QPushButton#runBtn:disabled {
    color: rgba(255,255,255,0.20);
    background: rgba(255,255,255,0.03);
    border-color: rgba(255,255,255,0.05);
}

QLabel#conHdr {
    color: rgba(255,255,255,0.15);
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 2.5px;
    background: transparent;
}

QTextEdit#console {
    background: rgba(8,8,10,0.75);
    color: rgba(255,255,255,0.42);
    border: 1px solid rgba(255,255,255,0.055);
    border-radius: 9px;
    padding: 12px 13px;
    font-family: 'Cascadia Code', 'Fira Code', 'Consolas', monospace;
    font-size: 12px;
    selection-background-color: rgba(255,255,255,0.10);
}
QScrollBar:vertical {
    background: transparent;
    width: 4px;
}
QScrollBar::handle:vertical {
    background: rgba(255,255,255,0.10);
    border-radius: 2px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
""")

    def _dp(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def _dm(self, e):
        if e.buttons() == Qt.MouseButton.LeftButton and self._drag_pos:
            self.move(e.globalPosition().toPoint() - self._drag_pos)

    def _toast(self, msg, ok=True):
        Toast(self, msg, ok)

    def log(self, text):
        self.logs.append(text)

    def select_file(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Videos", "",
            "Video Files (*.mp4 *.mkv *.mov *.avi *.webm);;All (*)"
        )
        if files:
            self.files = files
            n = len(files)
            self.drop_hint.setText(f"{n} file{'s' if n>1 else ''} selected")
            self.lbl_files.setText(f"{n} video{'s' if n>1 else ''} ready")
            self._toast(f"{n} file{'s' if n>1 else ''} loaded")

    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if folder:
            self.output_dir = folder
            short = folder if len(folder) < 34 else "…" + folder[-32:]
            self.lbl_out.setText(short)
            self._toast("Output folder set")

    def run_process(self):
        if not self.files or not self.output_dir:
            self._toast("Select files and output folder first", ok=False)
            return

        dlg = ConfirmDialog(self, len(self.files))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        self.logs.clear()
        self.progress.show()
        self.btn_run.setEnabled(False)
        self.btn_run.setText("Processing …")

        self.worker = Worker(self.files, self.output_dir)
        self.worker.log.connect(self.log)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.finished.connect(self._done)
        self.worker.start()

    def _done(self):
        self.progress.setValue(100)
        self.progress.hide()
        self.progress.setValue(0)
        self.btn_run.setEnabled(True)
        self.btn_run.setText("Start Conversion")
        self._toast("Conversion complete")
        self.log("\nDone.")

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QBrush(QColor(9, 9, 11)))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = App()
    win.resize(520, 660)
    win.show()
    sys.exit(app.exec())