#!/usr/bin/env python3
"""Render ANSI-coloured terminal output as a crisp SVG "terminal window" (stdlib only).

Usage: some-cli --color | python tools/ansi2svg.py --title "my-cli demo" > assets/demo.svg
"""
from __future__ import annotations

import argparse
import re
import sys
from html import escape

FG = {30: "#4b5263", 31: "#ff6b81", 32: "#3ddc97", 33: "#ffcb6b", 34: "#6aa9ff", 35: "#c792ea", 36: "#5ee7ff", 37: "#d8dee9",
      90: "#7f8aa8", 91: "#ff7a93", 92: "#5ff0a8", 93: "#ffe08a", 94: "#82b1ff", 95: "#e0a8ff", 96: "#89f0ff", 97: "#ffffff"}
BG = {40: "#4b5263", 41: "#e5374f", 42: "#1f9d63", 43: "#c99a1a", 44: "#2f62c9", 45: "#8e44ad", 46: "#138a9e", 47: "#d8dee9",
      100: "#4b5263", 101: "#ff5c7a", 102: "#2fbf7a"}
SGR = re.compile(r"\x1b\[([0-9;]*)m")
DEFAULT_FG = "#c9d1d9"


def parse(line: str):
    segs, style, pos = [], {"fg": None, "bg": None, "bold": False, "dim": False}, 0
    for m in SGR.finditer(line):
        if m.start() > pos:
            segs.append((line[pos:m.start()], dict(style)))
        codes = [int(c) for c in m.group(1).split(";") if c] or [0]
        for c in codes:
            if c == 0:
                style = {"fg": None, "bg": None, "bold": False, "dim": False}
            elif c == 1:
                style["bold"] = True
            elif c == 2:
                style["dim"] = True
            elif c in FG:
                style["fg"] = FG[c]
            elif c in BG:
                style["bg"] = BG[c]
            elif c == 39:
                style["fg"] = None
            elif c == 49:
                style["bg"] = None
        pos = m.end()
    if pos < len(line):
        segs.append((line[pos:], dict(style)))
    return segs


def render(text: str, title: str, max_cols: int = 132) -> str:
    lines = text.rstrip("\n").split("\n")
    cw, lh, pad, top = 8.4, 19, 22, 52
    cols = min(max_cols, max((len(SGR.sub("", ln)) for ln in lines), default=40))
    width = int(pad * 2 + cols * cw) + 4
    height = int(top + len(lines) * lh + pad)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
           '<defs><linearGradient id="bar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1c2230"/><stop offset="1" stop-color="#161b26"/></linearGradient></defs>',
           f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" fill="#0d1117" stroke="#30363d"/>',
           f'<path d="M12.5 0.5h{width - 25}a12 12 0 0 1 12 12v22.5h-{width - 1}v-22.5a12 12 0 0 1 12-12z" fill="url(#bar)"/>',
           '<circle cx="22" cy="18" r="6" fill="#ff5f57"/><circle cx="42" cy="18" r="6" fill="#febc2e"/><circle cx="62" cy="18" r="6" fill="#28c840"/>',
           f'<text x="{width / 2:.0f}" y="22" fill="#8b949e" font-family="Inter,Segoe UI,Helvetica,Arial,sans-serif" font-size="12.5" text-anchor="middle">{escape(title)}</text>',
           '<g font-family="JetBrains Mono,SFMono-Regular,Menlo,Consolas,Liberation Mono,monospace" font-size="13.6">']
    for i, line in enumerate(lines):
        y = top + i * lh + 13
        col = 0
        for seg, st in parse(line):
            seg = seg[: max(0, cols - col)]
            if not seg:
                continue
            x = pad + col * cw
            if st["bg"]:
                out.append(f'<rect x="{x:.1f}" y="{y - 13.5:.1f}" width="{len(seg) * cw:.1f}" height="{lh - 1}" rx="3" fill="{st["bg"]}"/>')
            lead = len(seg) - len(seg.lstrip(" "))
            if seg.strip():
                x += lead * cw
                attrs = f'fill="{st["fg"] or DEFAULT_FG}"'
                if st["bold"]:
                    attrs += ' font-weight="700"'
                if st["dim"]:
                    attrs += ' fill-opacity="0.62"'
                out.append(f'<text x="{x:.1f}" y="{y}" {attrs} xml:space="preserve">{escape(seg.lstrip(" "))}</text>')
            col += len(seg)
    out += ["</g>", "</svg>"]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--title", default="terminal")
    ap.add_argument("--prompt", help="command line to show as the first line")
    ap.add_argument("--max-lines", type=int, default=0)
    args = ap.parse_args()
    data = sys.stdin.read()
    lines = data.rstrip("\n").split("\n")
    if args.max_lines and len(lines) > args.max_lines:
        lines = lines[: args.max_lines] + ["\x1b[2m  … (output truncated for the screenshot)\x1b[0m"]
    if args.prompt:
        lines = [f"\x1b[1;92m$\x1b[0m \x1b[1m{args.prompt}\x1b[0m", ""] + lines
    sys.stdout.write(render("\n".join(lines), args.title))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
