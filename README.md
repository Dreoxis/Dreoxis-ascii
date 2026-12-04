# Dreoxis-ascii

Small python scripts that turn a video into colored ascii. You can play it straight in the terminal or export it as an mp4.

There are three scripts:

- `ascii_words.py` draws the video with a word that repeats (`evangelion-evangelion-...`), colored from the footage, on a black background with a few sparkles. The mp4 export adds a glow.
- `ascii_terminal_hd.py` is a terminal player. Each character is chosen by how well its shape matches that part of the image, which keeps edges a lot sharper than a plain brightness ramp.
- `ascii_video_hd.py` renders a 1080p ascii mp4 and keeps the original audio.

## Install

Python 3.9+.

```
git clone https://github.com/Dreoxis/Dreoxis-ascii.git
cd Dreoxis-ascii
pip install -r requirements.txt
```

Exporting needs ffmpeg. If you don't have it installed, `imageio-ffmpeg` (already in requirements) is used instead.

## Usage

Play in the terminal:

```
python ascii_words.py video.mp4
python ascii_words.py video.mp4 --text "hello-"

python ascii_terminal_hd.py video.mp4
python ascii_terminal_hd.py video.mp4 --blocks
python ascii_terminal_hd.py video.mp4 --mono
```

Export to mp4:

```
python ascii_video_hd.py video.mp4
python ascii_video_hd.py video.mp4 out.mp4 --cols 480
python ascii_words.py video.mp4 --save out.mp4
```

Flags:

- `--text` word or sentence to repeat (`ascii_words.py`, default `evangelion-`). End it with a dash or a space so the words don't stick together.
- `--save` export to an mp4 instead of playing (`ascii_words.py`)
- `--cols` number of character columns for exports, default 320
- `--blocks` use half block characters, two pixels per character, most detail
- `--mono` black and white
- `--frames` only render the first N frames, handy for a quick test

Ctrl+C stops playback.

## Tips

The terminal is the limit on quality: more columns means more detail. Go fullscreen and zoom out a few times (ctrl and minus). A terminal with truecolor support helps a lot (Windows Terminal, iTerm2, kitty, gnome-terminal, vscode). The old `cmd.exe` window can get the colors wrong.

If playback stutters, zoom out less or try `--mono` / `--blocks`. The player drops frames to stay in sync, it never slows the video down.

## Common errors

- `No module named 'PIL'`: `pip install pillow`
- `ffmpeg not found`: `pip install imageio-ffmpeg`
- `can't open file`: the script isn't in the folder you're in, check with `dir` (windows) or `ls`

## How it works

Each frame is resized to the terminal size, sharpened, and contrast is boosted locally (CLAHE). After that it depends on the script: either every cell gets the glyph whose bitmap is closest to the pixels under it, or a repeating word is colored from the image. The terminal players print ansi color codes, the exporters draw the characters into frames and pipe them to ffmpeg.

## Note

No videos are included in this repo, use your own or something you have the rights to.

## License

MIT
