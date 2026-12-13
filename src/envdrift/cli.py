"""envdrift command line interface."""
from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .report import fails, generate_example, render_json, render_markdown, render_sarif, render_text, use_color
from .rules import RULES, analyze
from .scanner import scan


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="envdrift",
        description="Catch .env drift before it breaks your deploy: cross-checks code, .env.example, "
                    ".env.* files, docker-compose and GitHub Actions.")
    p.add_argument("path", nargs="?", default=".", help="project root to scan (default: .)")
    p.add_argument("-f", "--format", choices=["text", "json", "markdown", "sarif"], default="text")
    p.add_argument("-o", "--output", help="write the report to a file instead of stdout")
    p.add_argument("--fail-on", choices=["error", "warning", "note", "never"], default="error",
                   help="exit 1 when a finding at or above this severity exists (default: error)")
    p.add_argument("--ignore", action="append", default=[], metavar="VAR", help="ignore a variable (repeatable)")
    p.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="skip paths matching GLOB (repeatable)")
    p.add_argument("--generate-example", nargs="?", const="-", metavar="FILE",
                   help="write a fresh .env.example built from code usage (to FILE, or stdout)")
    p.add_argument("--no-matrix", action="store_true", help="hide the drift matrix in text output")
    p.add_argument("--no-color", action="store_true")
    p.add_argument("--list-rules", action="store_true", help="print all rules and exit")
    p.add_argument("--version", action="version", version=f"envdrift {__version__}")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.list_rules:
        for rid, (name, sev, desc) in RULES.items():
            print(f"{rid}  {sev:<7}  {name:<24} {desc}")
        return 0
    if not os.path.isdir(args.path):
        print(f"envdrift: not a directory: {args.path}", file=sys.stderr)
        return 2
    ignore = list(args.ignore) + [v for v in os.environ.get("ENVDRIFT_IGNORE", "").replace(",", " ").split() if v]
    proj = scan(args.path, tuple(args.exclude))
    if args.generate_example:
        text = generate_example(proj)
        if args.generate_example == "-":
            sys.stdout.write(text)
        else:
            with open(args.generate_example, "w", encoding="utf-8") as fh:
                fh.write(text)
            print(f"envdrift: wrote {args.generate_example}", file=sys.stderr)
        return 0
    findings = analyze(proj, ignore)
    if args.format == "text":
        color = not args.no_color and (use_color() if not args.output else False)
        text = render_text(proj, findings, color=color, show_matrix=not args.no_matrix)
    elif args.format == "json":
        text = render_json(proj, findings)
    elif args.format == "markdown":
        text = render_markdown(proj, findings)
    else:
        text = render_sarif(proj, findings)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return 1 if fails(findings, args.fail_on) else 0
