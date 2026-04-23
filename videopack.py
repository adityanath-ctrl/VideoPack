import os
import sys
import subprocess
import json
import zipfile
import shutil
from pathlib import Path

NVIDIA_ENCODER = "h264_nvenc"
INTEL_ENCODER = "h264_qsv"
BASIC_ENCODER = "libx264"


def get_base_dir():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent


BASE_DIR = get_base_dir()


def resolve_binaries():
    """
    Priority:
    1. ENV variables
    2. bundled ./thirdparty
    3. system PATH
    """
    ffmpeg = os.environ.get("FFMPEG_PATH")
    ffprobe = os.environ.get("FFPROBE_PATH")

    if ffmpeg and ffprobe:
        return ffmpeg, ffprobe

    # bundled
    ffmpeg_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    ffprobe_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"

    local_ffmpeg = BASE_DIR / "thirdparty" / ffmpeg_name
    local_ffprobe = BASE_DIR / "thirdparty" / ffprobe_name

    if local_ffmpeg.exists() and local_ffprobe.exists():
        return str(local_ffmpeg), str(local_ffprobe)

    # fallback system
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")

    if ffmpeg and ffprobe:
        return ffmpeg, ffprobe

    raise RuntimeError("FFmpeg/FFprobe not found")


FFMPEG_BIN, FFPROBE_BIN = resolve_binaries()



class FFmpegContext:
    def __init__(self, files, output_dir):
        self.files = files
        self.output_dir = Path(output_dir)
        self.encoder = BASIC_ENCODER
        self.detect_encoder()

    def test_encoder(self, encoder):
        cmd = [
            FFMPEG_BIN,
            "-f", "lavfi",
            "-i", "testsrc=duration=3:size=1280x720:rate=30",
            "-c:v", encoder,
            "-preset", "fast",
            "-f", "null",
            "-"
        ]

        try:
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=10
            )
            
            return result.returncode == 0

        except Exception as e:
            print("Error:", e)
            return False

    def detect_encoder(self):
        for enc in [NVIDIA_ENCODER, INTEL_ENCODER, BASIC_ENCODER]:
            if self.test_encoder(enc):
                self.encoder = enc
                break



def get_duration(input_file):
    cmd = [
        FFPROBE_BIN,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        input_file
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
        return float(result.stdout.strip())
    except:
        return 0.0


def write_metadata(out_dir, duration):
    meta_path = Path(out_dir) / "metadata.json"
    with open(meta_path, "w") as f:
        json.dump({"duration": round(duration, 2)}, f)


def create_dirs(base):
    (base / "v0").mkdir(parents=True, exist_ok=True)
    (base / "v1").mkdir(parents=True, exist_ok=True)


def create_thumbnail(input_file, out_dir):
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-i", input_file,
        "-ss", "00:00:01",
        "-vframes", "1",
        str(Path(out_dir) / "thumbnail.jpg")
    ]
    subprocess.run(cmd)


def build_ffmpeg_command(ctx, input_file, out_dir):
    out_dir_posix = Path(out_dir).as_posix()

    if ctx.encoder == NVIDIA_ENCODER:
        filter_complex = "[0:v]split=2[v0][v1];[v1]scale_cuda=854:480[v1out]"
        hwaccel = ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
        preset = ["-preset", "p4"]

    elif ctx.encoder == INTEL_ENCODER:
        filter_complex = "[0:v]split=2[v0][v1];[v1]scale_qsv=854:480[v1out]"
        hwaccel = ["-hwaccel", "qsv"]
        preset = ["-preset", "veryfast"]

    else:
        filter_complex = "[0:v]split=2[v0][v1];[v1]scale=854:480[v1out]"
        hwaccel = []
        preset = ["-preset", "veryfast"]

    return [
        FFMPEG_BIN,
        "-y",
        *hwaccel,
        "-i", input_file,

        "-filter_complex", filter_complex,

        "-map", "[v0]",
        "-map", "0:a?",
        "-map", "[v1out]",
        "-map", "0:a?",

        "-c:v", ctx.encoder,
        "-b:v:0", "4000k",
        "-b:v:1", "1000k",

        *preset,

        "-g", "120",
        "-keyint_min", "120",
        "-sc_threshold", "0",

        "-c:a", "aac",
        "-b:a", "128k",

        "-f", "hls",

        # ✅ FIXED VAR STREAM MAP
        "-var_stream_map", "v:0,a:0 v:1,a:1",

        "-master_pl_name", "master.m3u8",
        "-hls_time", "6",
        "-hls_list_size", "0",
        "-hls_flags", "independent_segments",
        "-hls_playlist_type", "vod",

        "-hls_segment_filename",
        f"{out_dir_posix}/v%v/segment_%03d.ts",

        f"{out_dir_posix}/v%v/index.m3u8"
    ]


def zip_folder(folder_path):
    zip_path = f"{folder_path}.zip"

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(folder_path):
            for file in files:
                full_path = Path(root) / file
                rel_path = full_path.relative_to(folder_path)
                z.write(full_path, arcname=rel_path.as_posix())


def delete_folder(folder_path):
    shutil.rmtree(folder_path, ignore_errors=True)


def process_all(ctx):
    for i, input_file in enumerate(ctx.files):
        name = Path(input_file).stem
        out_dir = ctx.output_dir / name

        print(f"\nProcessing ({i+1}/{len(ctx.files)}): {name}")

        create_dirs(out_dir)
        create_thumbnail(input_file, out_dir)

        duration = get_duration(input_file)
        write_metadata(out_dir, duration)

        cmd = build_ffmpeg_command(ctx, input_file, out_dir)
        subprocess.run(cmd)

        zip_folder(out_dir)
        delete_folder(out_dir)

        print(f"DONE: {name}")



import sys

BANNER = r"""
 __     ___     _           ____            _    
 \ \   / (_) __| | ___  ___|  _ \ __ _  ___| | __
  \ \ / /| |/ _` |/ _ \/ _ \ |_) / _` |/ __| |/ /
   \ V / | | (_| |  __/  __/  __/ (_| | (__|   < 
    \_/  |_|\__,_|\___|\___|_|   \__,_|\___|_|\_\
                                                 
        VideoPack CLI - FFmpeg Automation Tool
"""

def main():
    print(BANNER)

    if len(sys.argv) < 3:
        print("❌ Error: Invalid usage\n")
        print("👉 Usage:")
        print("   videopack <input files...> <output_dir>\n")
        print("💡 Example:")
        print("   videopack video1.mp4 video2.mp4 output_folder\n")
        sys.exit(1)

    *files, output_dir = sys.argv[1:]

    print("📂 Input Files:")
    for f in files:
        print(f"   - {f}")

    print(f"\n📁 Output Directory: {output_dir}\n")

    ctx = FFmpegContext(files, output_dir)

    print("⚙️  Configuration:")
    print(f"   Encoder : {ctx.encoder}")
    print(f"   FFmpeg  : {FFMPEG_BIN}\n")

    print("🚀 Starting processing...\n")

    process_all(ctx)

    print("\n✅ Done! All files processed successfully.")

if __name__ == "__main__":
    main()