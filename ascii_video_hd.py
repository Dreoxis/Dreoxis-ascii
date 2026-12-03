"""Convert a video to a colored ascii mp4 (1080p by default, audio kept).

    python ascii_video_hd.py video.mp4
    python ascii_video_hd.py video.mp4 out.mp4 --cols 480
    python ascii_video_hd.py video.mp4 --frames 60      # quick test

Needs ffmpeg in the PATH, or `pip install imageio-ffmpeg`.
"""
import argparse
import os
import shutil
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

CELL_W, CELL_H = 6, 12
FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
    "C:/Windows/Fonts/cour.ttf",
    "DejaVuSansMono.ttf",
]


def load_glyphs():
    font = None
    for p in FONT_PATHS:
        try:
            font = ImageFont.truetype(p, 10)
            break
        except OSError:
            continue
    if font is None:
        sys.exit("no monospace font found, add one to FONT_PATHS")
    bitmaps = []
    for c in range(32, 127):
        im = Image.new("L", (CELL_W, CELL_H), 0)
        ImageDraw.Draw(im).text((0, 0), chr(c), fill=255, font=font)
        bitmaps.append(np.array(im, dtype=np.float32) / 255)
    return np.stack(bitmaps)


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit("ffmpeg not found, try: pip install imageio-ffmpeg")


def main():
    ap = argparse.ArgumentParser(description="video to ascii mp4")
    ap.add_argument("src")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--cols", type=int, default=320)
    ap.add_argument("--mono", action="store_true")
    ap.add_argument("--frames", type=int, default=0, help="only do the first N frames")
    args = ap.parse_args()

    ffmpeg = find_ffmpeg()
    out = args.out or os.path.splitext(args.src)[0] + "_ascii.mp4"

    cap = cv2.VideoCapture(args.src)
    if not cap.isOpened():
        sys.exit(f"can't open {args.src}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    sw, sh = int(cap.get(3)), int(cap.get(4))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    cols = args.cols - args.cols % 2
    rows = max(1, round(cols * CELL_W * sh / sw / CELL_H))
    width, height = cols * CELL_W, rows * CELL_H
    width, height = width - width % 2, height - height % 2
    print(f"output: {width}x{height} ({cols}x{rows} chars), {fps:.0f} fps")

    glyphs = load_glyphs()
    coverage = glyphs.mean(axis=(1, 2))
    max_cov = coverage.max()
    flat = glyphs.reshape(len(glyphs), -1)
    sq = (flat ** 2).sum(1)
    n_pix = CELL_H * CELL_W

    enc = subprocess.Popen(
        [ffmpeg, "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
         "-i", args.src, "-map", "0:v", "-map", "1:a?",
         "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-shortest", out],
        stdin=subprocess.PIPE)

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    done = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok or (args.frames and done >= args.frames):
                break

            # work at the final resolution: sharpen + local contrast
            big = cv2.resize(frame, (cols * CELL_W, rows * CELL_H), interpolation=cv2.INTER_CUBIC)
            blur = cv2.GaussianBlur(big, (0, 0), 1.2)
            big = cv2.addWeighted(big, 1.7, blur, -0.7, 0)
            lab = cv2.cvtColor(big, cv2.COLOR_BGR2LAB)
            lab[:, :, 0] = clahe.apply(lab[:, :, 0])
            big = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

            # stretch brightness so dark scenes aren't just black
            gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)
            lo, hi = np.percentile(gray[::4, ::4], (2, 99.5))
            hi = max(hi, lo + 40)
            lut = (np.clip((np.arange(256, dtype=np.float32) - lo) / (hi - lo), 0, 1) ** 0.75 * 255).astype(np.uint8)
            big = cv2.LUT(big, lut)

            # pick the glyph closest in shape and density for every cell
            gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255 * max_cov * 1.05
            patches = gray.reshape(rows, CELL_H, cols, CELL_W).transpose(0, 2, 1, 3).reshape(rows * cols, -1)
            mean = patches.mean(axis=1, keepdims=True)
            score = sq[None, :] - 2 * (patches @ flat.T) + 6.0 * n_pix * (coverage[None, :] - mean) ** 2
            best = np.argmin(score, axis=1)

            cell = cv2.resize(big, (cols, rows), interpolation=cv2.INTER_AREA)[:, :, ::-1].astype(np.float32)
            if args.mono:
                color = np.full_like(cell, 255.0)
            else:
                peak = cell.max(axis=2, keepdims=True)
                lum = cell.mean(axis=2, keepdims=True) / 255
                color = np.clip(cell / np.maximum(peak, 1) * 255 * (0.75 + 0.25 * np.sqrt(lum)), 0, 255)

            img = glyphs[best].reshape(rows, cols, CELL_H, CELL_W)[..., None] * color[:, :, None, None, :]
            img = img.transpose(0, 2, 1, 3, 4).reshape(rows * CELL_H, cols * CELL_W, 3)[:height, :width]
            enc.stdin.write(np.clip(img, 0, 255).astype(np.uint8).tobytes())

            done += 1
            if done % 50 == 0:
                print(f"\r{done}/{total} frames", end="", flush=True)
    finally:
        enc.stdin.close()
        enc.wait()
        cap.release()
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
