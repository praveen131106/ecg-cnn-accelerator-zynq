#!/usr/bin/env python3
"""
log_to_png.py - render a simulation/command log into a readable PNG for the report.

    python tools/log_to_png.py --log results/win/tb_mac_pe.log --cmd "vvp build/tb_mac_pe.vvp" \
        --out evidence/tb_mac_pe.png [--title "G2 conv2"] [--max-lines 60]

The PNG shows: a title, the exact command, the log's last-modified timestamp, the
SHA-256 of the log file (so anyone can check the picture against the file), the log
text itself (long logs: first and last lines with a marker in between), and the
caption "Rendered from the simulation log - not a board or Vivado screenshot."

It never changes the log. Needs Pillow.
"""
import argparse
import datetime
import hashlib
import os

from PIL import Image, ImageDraw, ImageFont

CAPTION = "Rendered from the simulation log - not a board or Vivado screenshot."
FONT_CANDIDATES = [r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\cour.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]


def font(size):
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def wrap(line, width):
    out = []
    while len(line) > width:
        out.append(line[:width])
        line = "    " + line[width:]
    out.append(line)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--cmd", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--max-lines", type=int, default=60)
    ap.add_argument("--width", type=int, default=120, help="characters per line")
    a = ap.parse_args()

    raw = open(a.log, "rb").read()
    sha = hashlib.sha256(raw).hexdigest()
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").rstrip("\n")
    lines = text.split("\n") if text else ["(log is empty)"]
    if len(lines) > a.max_lines:
        head = a.max_lines // 3
        tail = a.max_lines - head - 1
        lines = lines[:head] + [f"... ({len(lines) - head - tail} lines omitted; full text in the log file) ..."] + lines[-tail:]
    body = []
    for l in lines:
        body += wrap(l, a.width)

    mtime = datetime.datetime.fromtimestamp(os.path.getmtime(a.log)).strftime("%Y-%m-%d %H:%M:%S")
    header = [a.title or os.path.basename(a.log),
              f"command : {a.cmd}",
              f"log file: {a.log.replace(os.sep, '/')}   (last modified {mtime})",
              f"SHA-256 : {sha}",
              "-" * a.width]
    header = [h2 for h in header for h2 in wrap(h, a.width)]

    f, fb = font(16), font(19)
    cw = f.getbbox("M")[2]
    lh = 21
    W = cw * a.width + 40
    H = 20 + 28 + lh * (len(header) - 1 + len(body)) + 50
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    y = 15
    d.text((20, y), header[0], font=fb, fill="black")
    y += 30
    for h in header[1:]:
        d.text((20, y), h, font=f, fill=(60, 60, 60))
        y += lh
    for l in body:
        col = (0, 120, 0) if "PASS" in l else (190, 0, 0) if ("FAIL" in l or "MISMATCH" in l) else "black"
        d.text((20, y), l, font=f, fill=col)
        y += lh
    d.rectangle([0, H - 34, W, H], fill=(235, 235, 235))
    d.text((20, H - 28), CAPTION, font=f, fill=(90, 90, 90))
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    img.save(a.out)
    print(f"wrote {a.out}  (log sha256 {sha[:16]}...)")


if __name__ == "__main__":
    main()
