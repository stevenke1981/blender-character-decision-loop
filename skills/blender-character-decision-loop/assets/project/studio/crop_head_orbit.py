"""Reuse the single full-body 360 orbit video as the head orbit video by cropping the head ROI with FFmpeg.
Saves 50% of video generation credits by avoiding a separate head turntable video generation.

Usage:
  python crop_head_orbit.py [--src body/video/orbit.mp4] [--out video/orbit.mp4] [--top-frac 0.0] [--height-frac 0.28] [--width 1280] [--height 720]
"""
import argparse
import shutil
import subprocess
from pathlib import Path


def resolve_ffmpeg(explicit: str = "") -> str:
    if explicit:
        return explicit
    here = Path(__file__).resolve().parent
    hint = here / "ffmpeg.txt"
    if hint.is_file():
        cand = hint.read_text(encoding="utf-8").strip()
        if cand and Path(cand).is_file():
            return cand
    found = shutil.which("ffmpeg")
    if not found:
        raise RuntimeError("ffmpeg not found. Pass --ffmpeg or write its path to studio/ffmpeg.txt.")
    return found


def resolve_ffprobe(ffmpeg_bin: str) -> str:
    p = Path(ffmpeg_bin)
    sib = p.with_name("ffprobe.exe" if p.suffix.lower() == ".exe" else "ffprobe")
    if sib.is_file():
        return str(sib)
    found = shutil.which("ffprobe")
    if not found:
        raise RuntimeError("ffprobe not found.")
    return found


def probe_size(ffprobe_bin: str, video_path: Path) -> tuple[int, int]:
    out = subprocess.check_output([
        ffprobe_bin, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=s=x:p=0", str(video_path),
    ], text=True).strip()
    w, h = out.split("x")
    return int(w), int(h)


def parse_args():
    ap = argparse.ArgumentParser(description="Crop the head ROI out of the single full-body orbit video.")
    ap.add_argument("--src", type=Path, default=Path("body/video/orbit.mp4"))
    ap.add_argument("--out", type=Path, default=Path("video/orbit.mp4"))
    ap.add_argument("--top-frac", type=float, default=0.0, help="Top offset of head crop as fraction of video height (0..0.6).")
    ap.add_argument("--height-frac", type=float, default=0.28, help="Height of head crop as fraction of video height (0.1..0.8).")
    ap.add_argument("--width", type=int, default=1280, help="Output width (padded with pale blue #A9C8E8 to match studio frames).")
    ap.add_argument("--height", type=int, default=720, help="Output height.")
    ap.add_argument("--bg-hex", type=str, default="0xA9C8E8", help="Pad background colour.")
    ap.add_argument("--ffmpeg", type=str, default="", help="Explicit ffmpeg executable path.")
    return ap.parse_args()


def main():
    args = parse_args()
    if not args.src.is_file():
        raise FileNotFoundError(f"Missing source orbit video: {args.src}")
    if not (0.0 <= args.top_frac <= 0.6 and 0.1 <= args.height_frac <= 0.8):
        raise ValueError("Invalid --top-frac or --height-frac range.")

    ffmpeg = resolve_ffmpeg(args.ffmpeg)
    ffprobe = resolve_ffprobe(ffmpeg)
    sw, sh = probe_size(ffprobe, args.src)

    ch = max(16, int(round(sh * args.height_frac)) & ~1)
    cw = min(sw, ch) & ~1  # keep square head region centered horizontally
    cx = max(0, ((sw - cw) // 2) & ~1)
    cy = max(0, min(sh - ch, int(round(sh * args.top_frac)) & ~1))

    # Crop square head ROI, scale cleanly to fit output height, and pad horizontally with background colour
    vf = (
        f"crop={cw}:{ch}:{cx}:{cy},"
        f"scale=-2:{args.height}:flags=lanczos,"
        f"pad={args.width}:{args.height}:(ow-iw)/2:0:color={args.bg_hex}"
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        ffmpeg, "-y", "-v", "error", "-i", str(args.src),
        "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-an",
        str(args.out),
    ], check=True)
    print(f"CROPPED HEAD ORBIT: {args.src} ({sw}x{sh}) crop=({cx},{cy},{cw},{ch}) -> {args.out} ({args.width}x{args.height})")


if __name__ == "__main__":
    main()
