# 🎬 VideoPack

**VideoPack** is a cross-platform command-line tool that converts video files into **HLS (HTTP Live Streaming)** format with multiple quality levels, generates thumbnails, extracts metadata, and packages everything into a `.zip` archive.

It is designed to be **portable**, **fast**, and **production-ready**.

---

## 🚀 Features

* 🔄 Convert videos into **HLS streaming format**
* 🎚️ Multi-bitrate output (720p + 480p)
* ⚡ Automatic encoder selection:

  * NVIDIA (`h264_nvenc`)
  * Intel (`h264_qsv`)
  * CPU fallback (`libx264`)
* 🖼️ Thumbnail generation
* ⏱️ Duration metadata extraction
* 📦 Automatic ZIP packaging
* 🌍 Cross-platform support (Windows, Linux, macOS)
* 🧠 Smart FFmpeg detection (bundled / system / env)

---

## 📁 Output Structure

Each input video produces:

```
output/
 └── video_name/
     ├── master.m3u8
     ├── thumbnail.jpg
     ├── metadata.json
     ├── v0/
     │   ├── index.m3u8
     │   └── segment_000.ts
     └── v1/
         ├── index.m3u8
         └── segment_000.ts
```

Then it is packaged as:

```
video_name.zip
```

---

## ⚙️ Requirements

* Python 3.8+
* FFmpeg & FFprobe

---

## 🔧 FFmpeg Setup

VideoPack supports 3 ways to locate FFmpeg:

### 1. Bundled (Recommended)

```
videopack/
 ├── videopack.exe
 └── thirdparty/
     ├── ffmpeg.exe
     └── ffprobe.exe
```

---

### 2. Environment Variables

```bash
export FFMPEG_PATH=/usr/bin/ffmpeg
export FFPROBE_PATH=/usr/bin/ffprobe
```

Windows (PowerShell):

```powershell
$env:FFMPEG_PATH="C:\ffmpeg\bin\ffmpeg.exe"
$env:FFPROBE_PATH="C:\ffmpeg\bin\ffprobe.exe"
```

---

### 3. System PATH

If `ffmpeg` is installed globally:

```bash
ffmpeg -version
```

---

## ▶️ Usage

```bash
videopack <input files...> <output_dir>
```

### Example:

```bash
videopack input.mp4 output/
```

Or multiple files:

```bash
videopack video1.mp4 video2.mp4 output/
```

---

## ⚡ Encoder Selection Logic

VideoPack automatically selects the best available encoder:

1. NVIDIA GPU (`h264_nvenc`)
2. Intel GPU (`h264_qsv`)
3. CPU (`libx264`)

It **tests actual encoding capability**, not just availability.

---

## 📺 HLS Compatibility

* Uses standard `.m3u8` playlists
* Ensures **forward slash (`/`) paths** for compatibility
* Works with:

  * Smart TVs (webOS, etc.)
  * Safari
  * HLS.js (for Chrome/Firefox)

---

## 🧪 Development

Run directly with Python:

```bash
python videopack.py input.mp4 output/
```

---

## 📦 Build Executable (Windows)

Using PyInstaller:

```bash
pyinstaller --onefile \
  --add-binary "thirdparty/ffmpeg.exe;thirdparty" \
  --add-binary "thirdparty/ffprobe.exe;thirdparty" \
  videopack.py
```

---

## ⚠️ Notes

* HLS playlists must use `/` (not `\`)
* Output size depends on bitrate settings
* First run may be slower if binaries are bundled

---

## 🛠️ Future Improvements

* Adaptive bitrate ladder (360p–1080p+)
* DASH support
* Parallel encoding
* Web UI

---

## 📄 License

MIT License

---

## 👨‍💻 Author

Built by Evnevo 🚀

