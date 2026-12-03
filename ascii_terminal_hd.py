"""Colored ascii video player for the terminal.

    python ascii_terminal_hd.py video.mp4
    python ascii_terminal_hd.py video.mp4 --blocks   # half blocks, most detail
    python ascii_terminal_hd.py video.mp4 --mono     # black and white

Ctrl+C to quit. Zoom the terminal out (ctrl + minus) to get more columns.
"""
import os
import shutil
import sys
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

os.system("")  # ansi colors on windows

CELL_W, CELL_H = 6, 12  # reference cell used to compare character shapes
FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
    "C:/Windows/Fonts/cour.ttf",
    "DejaVuSansMono.ttf",
]
CLAHE = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))


class Glyphs:
    """bitmaps of the printable ascii characters"""

    def __init__(self):
        font = None
        for p in FONT_PATHS:
            try:
                font = ImageFont.truetype(p, 10)
                break
            except OSError:
                continue
        if font is None:
            sys.exit("no monospace font found")
        codes = range(32, 127)
        self.chars = np.array([chr(c) for c in codes])
        bitmaps = []
        for c in codes:
            im = Image.new("L", (CELL_W, CELL_H), 0)
            ImageDraw.Draw(im).text((0, 0), chr(c), fill=255, font=font)
            bitmaps.append(np.array(im, dtype=np.float32) / 255)
        self.bitmaps = np.stack(bitmaps)
        self.coverage = self.bitmaps.mean(axis=(1, 2))
        self.max_cov = self.coverage.max()
        self.flat = self.bitmaps.reshape(len(codes), -1)
        self.sq = (self.flat ** 2).sum(1)


def enhance(img):
    """sharpen, local contrast, stretch brightness"""
    blur = cv2.GaussianBlur(img, (0, 0), 1.2)
    img = cv2.addWeighted(img, 1.7, blur, -0.7, 0)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    lab[:, :, 0] = CLAHE.apply(lab[:, :, 0])
    img = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    lo, hi = np.percentile(gray[::4, ::4], (2, 99.5))
    hi = max(hi, lo + 40)
    lut = (np.clip((np.arange(256, dtype=np.float32) - lo) / (hi - lo), 0, 1) ** 0.75 * 255).astype(np.uint8)
    return cv2.LUT(img, lut)


def frame_ascii(frame, cols, rows, mono, g):
    big = enhance(cv2.resize(frame, (cols * CELL_W, rows * CELL_H), interpolation=cv2.INTER_AREA))
    gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255 * g.max_cov * 1.05
    patches = gray.reshape(rows, CELL_H, cols, CELL_W).transpose(0, 2, 1, 3).reshape(rows * cols, -1)

    # best glyph = closest in shape, with a penalty for the wrong density
    mean = patches.mean(axis=1, keepdims=True)
    score = g.sq[None, :] - 2 * (patches @ g.flat.T) \
        + 6.0 * CELL_W * CELL_H * (g.coverage[None, :] - mean) ** 2
    text = g.chars[np.argmin(score, axis=1)].reshape(rows, cols)

    if mono:
        return "\n".join("".join(r) for r in text.tolist())

    cell = cv2.resize(big, (cols, rows), interpolation=cv2.INTER_AREA)[:, :, ::-1].astype(np.float32)
    peak = cell.max(axis=2, keepdims=True)
    lum = cell.mean(axis=2, keepdims=True) / 255
    color = np.clip(cell / np.maximum(peak, 1) * 255 * (0.75 + 0.25 * np.sqrt(lum)), 0, 255)
    q = (color.astype(int) >> 3) << 3
    same = np.zeros((rows, cols), bool)
    same[:, 1:] = (q[:, 1:] == q[:, :-1]).all(-1)

    lines = []
    for y in range(rows):
        lines.append("".join(
            ch if keep else f"\x1b[38;2;{c[0]};{c[1]};{c[2]}m{ch}"
            for c, ch, keep in zip(q[y].tolist(), text[y].tolist(), same[y].tolist())))
    return "\x1b[0m\n".join(lines)


def frame_blocks(frame, cols, rows):
    h, w = frame.shape[:2]
    scale = min(cols / w, rows * 2 / h)
    cw, ch = max(1, int(w * scale)), max(2, int(h * scale) // 2 * 2)
    img = enhance(cv2.resize(frame, (cw, ch), interpolation=cv2.INTER_AREA))
    q = ((img[:, :, ::-1].astype(int) * 1.1 + 10).clip(0, 255).astype(int) >> 3) << 3
    top, bottom = q[0::2], q[1::2]
    same = np.zeros(top.shape[:2], bool)
    same[:, 1:] = (top[:, 1:] == top[:, :-1]).all(-1) & (bottom[:, 1:] == bottom[:, :-1]).all(-1)

    lines = []
    for y in range(top.shape[0]):
        lines.append("".join(
            "▀" if keep else f"\x1b[38;2;{a[0]};{a[1]};{a[2]};48;2;{b[0]};{b[1]};{b[2]}m▀"
            for a, b, keep in zip(top[y].tolist(), bottom[y].tolist(), same[y].tolist())))
    return "\x1b[0m\n".join(lines)


def play(path, blocks, mono):
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        sys.exit(f"can't open {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    glyphs = None if blocks else Glyphs()

    sys.stdout.write("\x1b[2J\x1b[?25l")
    try:
        start, shown = time.time(), 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            term_cols, term_rows = shutil.get_terminal_size()
            term_rows -= 1
            if blocks:
                text = frame_blocks(frame, term_cols, term_rows)
            else:
                h, w = frame.shape[:2]
                scale = min(term_cols / w, term_rows * 2 / h)
                cols, rows = max(1, int(w * scale)), max(1, int(h * scale / 2))
                text = frame_ascii(frame, cols, rows, mono, glyphs)
            sys.stdout.write("\x1b[H" + text + "\x1b[0m\x1b[J")
            sys.stdout.flush()

            shown += 1
            wait = start + shown / fps - time.time()
            if wait > 0:
                time.sleep(wait)
            else:  # too slow, skip frames to stay in sync
                for _ in range(int(-wait * fps)):
                    cap.grab()
                    shown += 1
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[?25h\x1b[0m\n")
        cap.release()


if __name__ == "__main__":
    files = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(files) != 1:
        sys.exit("usage: python ascii_terminal_hd.py video.mp4 [--blocks] [--mono]")
    play(files[0], "--blocks" in sys.argv, "--mono" in sys.argv)
