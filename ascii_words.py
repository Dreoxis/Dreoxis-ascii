"""Play a video in the terminal drawn with a repeating word, or export it to mp4.

    python ascii_words.py video.mp4
    python ascii_words.py video.mp4 --text "hello-"
    python ascii_words.py video.mp4 --save out.mp4

Ctrl+C to stop. Fullscreen + zoomed out terminal looks way better.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np

os.system("")  # turns on ansi colors in the windows console

THRESHOLD = 0.10       # darker than this stays black
PARTICLE_RATE = 0.006  # share of random sparkles in the dark areas
PARTICLES = np.array(list("01.:*+-'"))
CELL_W, CELL_H = 6, 12
FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
    "C:/Windows/Fonts/cour.ttf",
    "DejaVuSansMono.ttf",
]


def render_cells(frame, cols, rows, text, rng):
    """chars + colors for one frame"""
    small = cv2.resize(frame, (cols, rows), interpolation=cv2.INTER_AREA)
    blur = cv2.GaussianBlur(small, (0, 0), 1.5)
    small = cv2.addWeighted(small, 2.0, blur, -1.0, 0)  # sharpen a bit
    rgb = np.clip(small[:, :, ::-1].astype(np.float32) / 255, 0, 1)

    v = rgb.max(2)
    lit = v > THRESHOLD
    gain = (v ** 1.6 * 1.25)[..., None]
    color = rgb / np.maximum(v, 1e-3)[..., None] * gain

    word = np.array(list(text))
    xs, ys = np.meshgrid(np.arange(cols), np.arange(rows))
    chars = np.where(lit, word[(xs + 3 * ys) % len(word)], " ")

    sparks = ~lit & (rng.random((rows, cols)) < PARTICLE_RATE)
    chars = np.where(sparks, rng.choice(PARTICLES, (rows, cols)), chars)
    spark_color = np.array([0.45, 0.65, 1.0], np.float32) * rng.random((rows, cols, 1))
    color = np.where(sparks[..., None], spark_color, color)

    return chars, (np.clip(color, 0, 1) * 255).astype(np.uint8)


def to_ansi(chars, color):
    q = (color >> 3) << 3  # fewer distinct colors = fewer escape codes
    lines = []
    for y in range(chars.shape[0]):
        out, last = [], None
        for ch, c in zip(chars[y].tolist(), q[y].tolist()):
            if ch == " ":
                out.append(" ")
                continue
            c = tuple(c)
            if c != last:
                out.append(f"\x1b[38;2;{c[0]};{c[1]};{c[2]}m")
                last = c
            out.append(ch)
        lines.append("".join(out))
    return "\x1b[0m\n".join(lines)


def play(path, text):
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        sys.exit(f"can't open {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    rng = np.random.default_rng()

    sys.stdout.write("\x1b[2J\x1b[?25l")
    try:
        start, shown = time.time(), 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            term_cols, term_rows = shutil.get_terminal_size()
            term_rows -= 1
            h, w = frame.shape[:2]
            scale = min(term_cols / w, term_rows * 2 / h)
            cols, rows = max(1, int(w * scale)), max(1, int(h * scale / 2))

            chars, color = render_cells(frame, cols, rows, text, rng)
            pad = " " * ((term_cols - cols) // 2)
            body = to_ansi(chars, color).replace("\n", "\n" + pad)
            sys.stdout.write("\x1b[H" + pad + body + "\x1b[0m\x1b[J")
            sys.stdout.flush()

            shown += 1
            wait = start + shown / fps - time.time()
            if wait > 0:
                time.sleep(wait)
            else:  # running late, drop frames
                for _ in range(int(-wait * fps)):
                    cap.grab()
                    shown += 1
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[?25h\x1b[0m\n")
        cap.release()


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit("ffmpeg not found, try: pip install imageio-ffmpeg")


def load_font():
    from PIL import ImageFont
    for p in FONT_PATHS:
        try:
            return ImageFont.truetype(p, 10)
        except OSError:
            continue
    sys.exit("no monospace font found, add one to FONT_PATHS")


def export(src, out, text, cols):
    from PIL import Image, ImageDraw

    ffmpeg = find_ffmpeg()
    font = load_font()
    used = set(text) | set(PARTICLES.tolist())
    table = np.zeros((max(map(ord, used)) + 1, CELL_H, CELL_W), np.float32)
    for c in used:
        im = Image.new("L", (CELL_W, CELL_H), 0)
        ImageDraw.Draw(im).text((0, 0), c, fill=255, font=font)
        table[ord(c)] = np.array(im, np.float32) / 255

    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        sys.exit(f"can't open {src}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    sw, sh = int(cap.get(3)), int(cap.get(4))
    cols -= cols % 2
    rows = max(1, round(cols * CELL_W * sh / sw / CELL_H))
    width, height = cols * CELL_W, rows * CELL_H
    width, height = width - width % 2, height - height % 2
    print(f"output: {width}x{height}")

    enc = subprocess.Popen(
        [ffmpeg, "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
         "-i", src, "-map", "0:v", "-map", "1:a?",
         "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-shortest", out],
        stdin=subprocess.PIPE)

    rng = np.random.default_rng(1)
    done = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            chars, color = render_cells(frame, cols, rows, text, rng)
            codes = np.frompyfunc(ord, 1, 1)(chars).astype(int)
            img = table[codes][..., None] * color[:, :, None, None, :].astype(np.float32)
            img = img.transpose(0, 2, 1, 3, 4).reshape(rows * CELL_H, cols * CELL_W, 3)
            img = img[:height, :width] / 255

            # cheap bloom: blur a half size copy and add it back
            half = cv2.resize(img, (width // 2, height // 2), interpolation=cv2.INTER_AREA)
            glow1 = cv2.resize(cv2.GaussianBlur(half, (0, 0), 3), (width, height))
            glow2 = cv2.resize(cv2.GaussianBlur(half, (0, 0), 10), (width, height))
            img = np.clip(img + 0.9 * glow1 + 0.8 * glow2, 0, 1)

            enc.stdin.write((img * 255).astype(np.uint8).tobytes())
            done += 1
            if done % 50 == 0:
                print(f"\r{done} frames", end="", flush=True)
    finally:
        enc.stdin.close()
        enc.wait()
        cap.release()
    print(f"\nsaved {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="video to repeated-word ascii")
    ap.add_argument("src")
    ap.add_argument("--text", default="evangelion-", help="word to repeat")
    ap.add_argument("--save", help="export to this mp4 instead of playing")
    ap.add_argument("--cols", type=int, default=320, help="columns for the export")
    args = ap.parse_args()

    if args.save:
        export(args.src, args.save, args.text, args.cols)
    else:
        play(args.src, args.text)
