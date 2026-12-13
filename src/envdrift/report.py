"""Reporters: terminal, JSON, Markdown (PR comment), SARIF 2.1.0 and .env.example generation."""
from __future__ import annotations

import json
import os
import sys

from . import __version__
from .rules import IMPLICIT, RULES, SECRETISH, SEVERITY_RANK, looks_secret_value, matrix
from .scanner import Project

C = {"reset": "\x1b[0m", "bold": "\x1b[1m", "dim": "\x1b[2m", "red": "\x1b[31m", "green": "\x1b[32m",
     "yellow": "\x1b[33m", "blue": "\x1b[34m", "magenta": "\x1b[35m", "cyan": "\x1b[36m", "gray": "\x1b[90m",
     "bgred": "\x1b[41m\x1b[97m", "bgyellow": "\x1b[43m\x1b[30m", "bgblue": "\x1b[44m\x1b[97m"}
BADGE = {"error": ("bgred", " ERROR "), "warning": ("bgyellow", " WARN  "), "note": ("bgblue", " NOTE  ")}
URL = "https://github.com/iliyaghobady403-ops/envdrift"


def use_color(stream=None) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    stream = stream or sys.stdout
    return hasattr(stream, "isatty") and stream.isatty()


def summary(findings) -> dict:
    s = {"error": 0, "warning": 0, "note": 0}
    for f in findings:
        s[f.severity] += 1
    return s


def render_text(proj: Project, findings, color: bool = True, show_matrix: bool = True) -> str:
    def c(key, s):
        return f"{C[key]}{s}{C['reset']}" if color else s

    code_vars = {r.var for r in proj.code_refs}
    lines = [c("bold", f"envdrift {__version__}") + c("gray", f"  ·  {proj.files_scanned} files  ·  "
             f"{len(proj.env_files)} env files  ·  {len(code_vars)} vars read by code  ·  "
             f"{len({r.var for r in proj.compose_refs})} compose vars"), ""]
    files, rows = matrix(proj)
    if show_matrix and rows:
        w = max(len(k) for k, _ in rows) + 2
        cols = [os.path.basename(f) for f in files]
        cw = [max(len(x), 5) + 2 for x in cols]
        lines.append(c("bold", "  Drift matrix") + c("gray", "   ● set   ○ empty   ✗ missing"))
        lines.append("  " + " " * w + "".join(c("cyan", x.ljust(cw[i])) for i, x in enumerate(cols)))
        for k, cells in rows:
            row = "  " + k.ljust(w)
            for i, st in enumerate(cells):
                sym = {"set": c("green", "●"), "empty": c("yellow", "○"), "missing": c("red", "✗")}[st]
                row += sym + " " * (cw[i] - 1)
            lines.append(row)
        lines.append("")
    if not findings:
        lines.append(c("green", "  ✔ No drift found — code, .env.example, env files, compose and CI agree."))
        return "\n".join(lines) + "\n"
    for f in findings:
        key, label = BADGE[f.severity]
        loc = f"{f.file}:{f.line}" if f.line else f.file
        lines.append(f"  {c(key, label)} {c('bold', f.rule)} {c('gray', f.name)}")
        lines.append(f"          {f.message}")
        extra = "  " + c("cyan", "→ " + f.hint) if f.hint else ""
        if loc:
            lines.append(f"          {c('gray', loc)}{extra}")
        elif extra:
            lines.append("        " + extra)
    s = summary(findings)
    lines += ["", "  " + c("bold", "Summary: ") + c("red", f"{s['error']} errors") + c("gray", " · ")
              + c("yellow", f"{s['warning']} warnings") + c("gray", " · ") + c("blue", f"{s['note']} note" + ("" if s['note'] == 1 else "s"))]
    return "\n".join(lines) + "\n"


def render_json(proj: Project, findings) -> str:
    files, rows = matrix(proj, limit=10_000)
    return json.dumps({
        "tool": "envdrift", "version": __version__, "files_scanned": proj.files_scanned,
        "env_files": [{"path": e.path, "example": e.is_example, "production_like": e.prod_like,
                       "variables": sorted(e.entries)} for e in proj.env_files],
        "code_variables": sorted({r.var for r in proj.code_refs}),
        "compose_variables": sorted({r.var for r in proj.compose_refs}),
        "matrix": {"files": files, "rows": [{"var": k, "cells": cells} for k, cells in rows]},
        "summary": summary(findings),
        "findings": [f.to_dict() for f in findings],
    }, indent=2) + "\n"


def render_markdown(proj: Project, findings) -> str:
    s = summary(findings)
    icon = {"error": "🔴", "warning": "🟡", "note": "🔵"}
    out = ["## 🧭 envdrift report", ""]
    if not findings:
        out.append("✅ **No env drift** — code, `.env.example`, env files, compose and CI agree.")
    else:
        out.append(f"**{s['error']}** errors · **{s['warning']}** warnings · **{s['note']}** notes "
                   f"across {proj.files_scanned} files")
        out += ["", "| | Rule | Variable | Location | Problem |", "|---|---|---|---|---|"]
        for f in findings:
            loc = f"`{f.file}:{f.line}`" if f.line else (f"`{f.file}`" if f.file else "")
            var = f"`{f.var}`" if f.var else ""
            msg = f.message.replace("|", "\\|")
            out.append(f"| {icon[f.severity]} | {f.rule} {f.name} | {var} | {loc} | {msg} |")
    files, rows = matrix(proj)
    if rows:
        out += ["", "<details><summary>Drift matrix</summary>", "",
                "| Variable | " + " | ".join(f"`{f}`" for f in files) + " |",
                "|---" * (len(files) + 1) + "|"]
        sym = {"set": "✅", "empty": "⚪", "missing": "❌"}
        for k, cells in rows:
            out.append(f"| `{k}` | " + " | ".join(sym[x] for x in cells) + " |")
        out += ["", "</details>"]
    out += ["", f"<sub>Generated by <a href=\"{URL}\">envdrift</a> {__version__}</sub>"]
    return "\n".join(out) + "\n"


def render_sarif(proj: Project, findings) -> str:
    rules = [{"id": rid, "name": name, "shortDescription": {"text": desc},
              "defaultConfiguration": {"level": sev}, "helpUri": f"{URL}#rules"}
             for rid, (name, sev, desc) in RULES.items()]
    results = []
    for f in findings:
        r = {"ruleId": f.rule, "level": f.severity,
             "message": {"text": f.message + (f" — {f.hint}" if f.hint else "")}}
        if f.file:
            r["locations"] = [{"physicalLocation": {"artifactLocation": {"uri": f.file},
                                                    "region": {"startLine": max(1, f.line)}}}]
        results.append(r)
    return json.dumps({
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
        "runs": [{"tool": {"driver": {"name": "envdrift", "version": __version__, "informationUri": URL, "rules": rules}},
                  "results": results}]}, indent=2) + "\n"


def generate_example(proj: Project) -> str:
    existing = {}
    for ex in proj.examples:
        for k, e in ex.entries.items():
            existing.setdefault(k, e.value)
    code: dict = {}
    for r in proj.code_refs:
        code.setdefault(r.var, []).append(r)
    compose: dict = {}
    for r in proj.compose_refs:
        compose.setdefault(r.var, []).append(r)

    def value_for(k, refs):
        v = existing.get(k)
        if v is not None and not looks_secret_value(k, v):
            return v
        if SECRETISH.search(k.upper()):
            return ""
        for r in refs:
            if r.default is not None and len(r.default) < 120 and "(" not in r.default:
                return r.default
        return ""

    def where(refs):
        locs = []
        for r in refs:
            loc = f"{r.file}:{r.line}"
            if loc not in locs:
                locs.append(loc)
        more = f" (+{len(locs) - 2} more)" if len(locs) > 2 else ""
        return ", ".join(locs[:2]) + more

    req = sorted((k for k, refs in code.items() if any(not r.has_default for r in refs) and k not in IMPLICIT),
                 key=lambda k: (code[k][0].file, code[k][0].line))
    opt = sorted((k for k in code if k not in req and k not in IMPLICIT), key=lambda k: (code[k][0].file, code[k][0].line))
    comp = sorted(k for k in compose if k not in code and k not in IMPLICIT)
    other = sorted(k for k in existing if k not in code and k not in compose)
    out = ["# .env.example — generated by envdrift (" + URL + ")",
           "# Copy to .env and fill in real values. Never commit real secrets.", ""]
    if req:
        out.append("# ── Required (read by code without a default) ──")
        for k in req:
            out += [f"# used in {where(code[k])}", f"{k}={value_for(k, code[k])}"]
        out.append("")
    if opt:
        out.append("# ── Optional (code has a default) ──")
        for k in opt:
            d = next((r.default for r in code[k] if r.default is not None), None)
            note = f"  default: {d}" if d is not None and not SECRETISH.search(k.upper()) else ""
            out += [f"# used in {where(code[k])}{note}", f"{k}={value_for(k, code[k])}"]
        out.append("")
    if comp:
        out.append("# ── docker compose ──")
        for k in comp:
            out += [f"# used in {where(compose[k])}", f"{k}={value_for(k, compose[k])}"]
        out.append("")
    if other:
        out.append("# ── Kept from existing example (not referenced in code) ──")
        for k in other:
            v = existing[k]
            out.append(f"{k}={'' if looks_secret_value(k, v) else v}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def fails(findings, threshold: str) -> bool:
    if threshold == "never":
        return False
    t = SEVERITY_RANK[threshold]
    return any(SEVERITY_RANK[f.severity] >= t for f in findings)
