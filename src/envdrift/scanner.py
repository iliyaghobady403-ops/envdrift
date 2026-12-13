"""Discover env files, env-var references in code, docker-compose and CI usage (stdlib only)."""
from __future__ import annotations

import bisect
import fnmatch
import os
import re
import subprocess
from dataclasses import dataclass, field

NAME = r"[A-Za-z_][A-Za-z0-9_]*"
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".nuxt",
             ".svelte-kit", "vendor", "target", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", "coverage",
             ".terraform", ".idea", ".vscode", ".turbo", ".cache", "site-packages", "bower_components", ".output"}
CODE_LANG = {".py": "python", ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "js", ".tsx": "js",
             ".mts": "js", ".cts": "js", ".vue": "js", ".svelte": "js", ".astro": "js", ".rb": "ruby", ".go": "go",
             ".rs": "rust", ".php": "php", ".java": "jvm", ".kt": "jvm", ".kts": "jvm", ".scala": "jvm",
             ".cs": "dotnet"}
EXAMPLE_HINTS = ("example", "sample", "template", "dist", "defaults", "tmpl", "tpl")
MAX_BYTES = 1_500_000


@dataclass
class Ref:
    var: str
    file: str
    line: int
    kind: str
    has_default: bool = False
    default: str | None = None


@dataclass
class EnvEntry:
    value: str
    line: int


@dataclass
class EnvFile:
    path: str
    is_example: bool
    entries: dict = field(default_factory=dict)
    duplicates: list = field(default_factory=list)
    malformed: list = field(default_factory=list)
    tracked: bool = False

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def prod_like(self) -> bool:
        return not self.is_example and bool(re.search(r"prod|staging|stage|live|release", self.name.lower()))


@dataclass
class Project:
    root: str
    env_files: list = field(default_factory=list)
    code_refs: list = field(default_factory=list)
    compose_refs: list = field(default_factory=list)
    usage_refs: list = field(default_factory=list)
    provided: dict = field(default_factory=dict)
    compose_env_files: list = field(default_factory=list)
    files_scanned: int = 0

    @property
    def examples(self) -> list:
        return [e for e in self.env_files if e.is_example]

    @property
    def real_envs(self) -> list:
        return [e for e in self.env_files if not e.is_example]

    def provide(self, var: str, file: str, line: int, how: str) -> None:
        self.provided.setdefault(var, []).append((file, line, how))


def is_env_file(name: str) -> bool:
    n = name.lower()
    return n == ".env" or n.startswith(".env.") or n.endswith(".env") or n in ("env.example", "env.sample", "env.template")


def is_example_name(name: str) -> bool:
    n = name.lower().replace(".env", "")
    return any(h in n for h in EXAMPLE_HINTS)


# --------------------------------------------------------------------------- dotenv
_LINE = re.compile(r"^\s*(?:export\s+)?(" + NAME + r")\s*=\s?(.*)$")


def _close(buf: str, q: str) -> int:
    j = 0
    while True:
        j = buf.find(q, j)
        if j < 0:
            return -1
        if j > 0 and buf[j - 1] == "\\":
            j += 1
            continue
        return j


def parse_dotenv(text: str, path: str = ".env", is_example: bool = False) -> EnvFile:
    ef = EnvFile(path=path, is_example=is_example)
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        i += 1
        ln = i
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        m = _LINE.match(raw)
        if not m:
            ef.malformed.append((ln, s[:80]))
            continue
        key, rest = m.group(1), m.group(2).strip()
        if rest[:1] in ("'", '"'):
            q, buf = rest[0], rest[1:]
            end = _close(buf, q)
            while end < 0 and q == '"' and i < len(lines):
                buf += "\n" + lines[i]
                i += 1
                end = _close(buf, q)
            if end < 0:
                ef.malformed.append((ln, s[:80]))
                value = buf
            else:
                value = buf[:end]
            if q == '"':
                value = value.replace("\\n", "\n").replace('\\"', '"')
        else:
            value = re.split(r"\s+#", rest, maxsplit=1)[0].strip()
        if key in ef.entries:
            ef.duplicates.append((key, ln, ef.entries[key].line))
        ef.entries[key] = EnvEntry(value, ln)
    return ef


# --------------------------------------------------------------------------- source code
def _p(rx: str) -> re.Pattern:
    return re.compile(rx.replace("NAME", NAME))


Q = r"['\"`]"
PATTERNS = {
    "python": [
        (_p(r"\b(?:os\.)?environ\s*\[\s*['\"](?P<name>NAME)['\"]\s*\]"), "member"),
        (_p(r"\b(?:os\.)?environ\.(?:get|setdefault)\(\s*['\"](?P<name>NAME)['\"]\s*(?P<rest>,[^)]*)?\)"), "call"),
        (_p(r"\b(?:os\.)?getenv\(\s*['\"](?P<name>NAME)['\"]\s*(?P<rest>,[^)]*)?\)"), "call"),
        (_p(r"(?<![\w.])env(?:\.(?:str|int|bool|float|list|dict|json|url|db_url|db|cache_url|path|decimal))?\(\s*['\"](?P<name>NAME)['\"]\s*(?P<rest>,[^)]*)?\)"), "call"),
    ],
    "js": [
        (_p(r"\bprocess\.env\.(?P<name>NAME)\b"), "member"),
        (_p(r"\bprocess\.env\[\s*" + Q + r"(?P<name>NAME)" + Q + r"\s*\]"), "member"),
        (_p(r"\bimport\.meta\.env\.(?P<name>NAME)\b"), "member"),
        (_p(r"\bDeno\.env\.get\(\s*['\"](?P<name>NAME)['\"]\s*\)"), "member"),
        (_p(r"\bBun\.env\.(?P<name>NAME)\b"), "member"),
    ],
    "ruby": [
        (_p(r"\bENV\[\s*['\"](?P<name>NAME)['\"]\s*\]"), "member"),
        (_p(r"\bENV\.fetch\(\s*['\"](?P<name>NAME)['\"]\s*(?P<rest>,[^)]*)?\)"), "call"),
    ],
    "go": [
        (_p(r"\bos\.Getenv\(\s*\"(?P<name>NAME)\"\s*\)"), "member"),
        (_p(r"\bos\.LookupEnv\(\s*\"(?P<name>NAME)\"\s*\)"), "optional"),
    ],
    "rust": [
        (_p(r"\benv::var(?:_os)?\(\s*\"(?P<name>NAME)\"\s*\)"), "member"),
        (_p(r"(?<!option_)\benv!\(\s*\"(?P<name>NAME)\""), "member"),
        (_p(r"\boption_env!\(\s*\"(?P<name>NAME)\""), "optional"),
    ],
    "php": [
        (_p(r"\bgetenv\(\s*['\"](?P<name>NAME)['\"]\s*\)"), "member"),
        (_p(r"\$_ENV\[\s*['\"](?P<name>NAME)['\"]\s*\]"), "member"),
        (_p(r"(?<![\w>$])env\(\s*['\"](?P<name>NAME)['\"]\s*(?P<rest>,[^)]*)?\)"), "call"),
    ],
    "jvm": [(_p(r"\bSystem\.getenv\(\s*\"(?P<name>NAME)\"\s*\)"), "member")],
    "dotnet": [(_p(r"\bEnvironment\.GetEnvironmentVariable\(\s*\"(?P<name>NAME)\"\s*\)"), "member")],
}
_DEFAULT_AFTER = re.compile(
    r"^\s*(?:\|\||\?\?|\?:|\bor\b)\s*(?P<d>'[^']*'|\"[^\"]*\"|`[^`]*`|[\w.:/\-]+)"
    r"|^\s*\.(?:unwrap_or(?:_else|_default)?|orElse|or|presence|ok\(\))"
    r"|^\s*\{")
_ASSIGN_AFTER = re.compile(r"^\s*=(?!=)")
_DESTRUCT = re.compile(r"\{([^{}]*)\}\s*=\s*(?:process\.env|import\.meta\.env)\b")
_COMMENT_START = ("#", "//", "/*", "*", "<!--")


def _literal(s: str | None) -> str | None:
    if s is None:
        return None
    s = s.strip().lstrip(",").strip()
    s = re.sub(r"^(?:default|cast)\s*=\s*", "", s)
    s = s.split(",")[0].strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"`":
        return s[1:-1]
    return s or None


def scan_code(text: str, rel: str, lang: str) -> list:
    refs = []
    nl = [i for i, c in enumerate(text) if c == "\n"]

    def line_of(pos: int) -> int:
        return bisect.bisect_right(nl, pos - 1) + 1 if nl else 1

    lines = text.split("\n")
    for rx, kind in PATTERNS.get(lang, []):
        for m in rx.finditer(text):
            ln = line_of(m.start())
            if lines[ln - 1].lstrip().startswith(_COMMENT_START):
                continue
            after = text[m.end(): m.end() + 120]
            if _ASSIGN_AFTER.match(after):
                continue
            name = m.group("name")
            has_default, default = False, None
            rest = m.groupdict().get("rest")
            if kind == "optional":
                has_default = True
            elif kind == "call" and rest and rest.strip(", \t"):
                has_default, default = True, _literal(rest)
            if not has_default:
                d = _DEFAULT_AFTER.match(after)
                if d:
                    has_default, default = True, _literal(d.groupdict().get("d"))
            refs.append(Ref(name, rel, ln, "code:" + lang, has_default, default))
    if lang == "js":
        for m in _DESTRUCT.finditer(text):
            base = line_of(m.start())
            for item in m.group(1).split(","):
                item = item.strip()
                if not item or item.startswith("..."):
                    continue
                dm = re.match(r"^(" + NAME + r")\s*(?::\s*" + NAME + r")?\s*(?:=\s*(.+))?$", item, re.S)
                if dm:
                    refs.append(Ref(dm.group(1), rel, base, "code:js", dm.group(2) is not None, _literal(dm.group(2))))
    return refs


# --------------------------------------------------------------------------- docker compose / CI / Dockerfile
_INTERP = re.compile(r"(?<!\$)\$\{(?P<name>" + NAME + r")(?:(?P<op>:?[-?+])(?P<val>[^}]*))?\}|(?<![\$\w])\$(?P<bare>" + NAME + r")")
_WF_REF = re.compile(r"\$\{\{\s*(secrets|vars|env)\.(" + NAME + r")\s*\}\}")
_KEY_LINE = re.compile(r"^(\s*)(environment|env_file|env)\s*:\s*(.*)$")


def _strip_comment(raw: str) -> str:
    if raw.lstrip().startswith("#"):
        return ""
    return re.split(r"\s+#", raw, maxsplit=1)[0]


def scan_compose(text: str, rel: str, proj: Project, root: str) -> None:
    block, block_indent = None, -1
    for idx, raw in enumerate(text.splitlines(), 1):
        code = _strip_comment(raw)
        if not code.strip():
            continue
        indent = len(code) - len(code.lstrip())
        stripped = code.strip()
        for m in _INTERP.finditer(code):
            name = m.group("name") or m.group("bare")
            op = m.group("op") or ""
            if "-" in op or "+" in op:
                proj.compose_refs.append(Ref(name, rel, idx, "compose", True, m.group("val")))
            else:
                proj.compose_refs.append(Ref(name, rel, idx, "compose", False, None))
        if block and (indent > block_indent or (indent == block_indent and stripped.startswith("- "))):
            item = stripped[2:].strip() if stripped.startswith("- ") else stripped
            if block == "environment":
                item = item.strip("'\"")
                em = re.match(r"^(" + NAME + r")\s*(=|:)?\s*(.*)$", item)
                if em:
                    key, sep, val = em.groups()
                    if "$" in val:
                        pass  # value comes from the host via interpolation, recorded above
                    elif sep == "=" or (sep == ":" and val.strip() not in ("", "~", "null")):
                        proj.provide(key, rel, idx, "compose environment")
                    else:
                        proj.compose_refs.append(Ref(key, rel, idx, "compose-passthrough", False, None))
            elif block == "env_file":
                pm = re.match(r"^(?:path\s*:\s*)?['\"]?([^'\"]+?)['\"]?\s*$", item)
                if pm and not item.startswith(("required", "format")):
                    _record_env_file(pm.group(1), rel, idx, proj, root)
            continue
        block = None
        km = _KEY_LINE.match(code)
        if km and km.group(2) in ("environment", "env_file"):
            val = km.group(3).strip()
            if not val:
                block, block_indent = km.group(2), len(km.group(1))
            elif km.group(2) == "env_file" and not val.startswith(("[", "{")):
                _record_env_file(val.strip("'\""), rel, idx, proj, root)


def _record_env_file(path: str, rel: str, line: int, proj: Project, root: str) -> None:
    target = os.path.normpath(os.path.join(root, os.path.dirname(rel), path))
    proj.compose_env_files.append((rel, line, path, os.path.exists(target)))


def scan_workflow(text: str, rel: str, proj: Project) -> None:
    block_indent = None
    for idx, raw in enumerate(text.splitlines(), 1):
        code = _strip_comment(raw)
        if not code.strip():
            continue
        for m in _WF_REF.finditer(code):
            proj.usage_refs.append(Ref(m.group(2), rel, idx, "workflow:" + m.group(1)))
        indent = len(code) - len(code.lstrip())
        if block_indent is not None and indent > block_indent:
            em = re.match(r"^\s*(" + NAME + r")\s*:", code)
            if em:
                proj.provide(em.group(1), rel, idx, "CI env")
            continue
        block_indent = None
        km = re.match(r"^(\s*)env\s*:\s*$", code)
        if km:
            block_indent = len(km.group(1))


def scan_dockerfile(text: str, rel: str, proj: Project) -> None:
    for idx, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        m = re.match(r"^ENV\s+(.+)$", s, re.I)
        if m:
            body = m.group(1)
            pairs = re.findall(r"(" + NAME + r")=", body)
            if not pairs:
                sm = re.match(r"^(" + NAME + r")\s+\S", body)
                pairs = [sm.group(1)] if sm else []
            for k in pairs:
                proj.provide(k, rel, idx, "Dockerfile ENV")
            for im in _INTERP.finditer(body):
                proj.usage_refs.append(Ref(im.group("name") or im.group("bare"), rel, idx, "dockerfile"))
        m = re.match(r"^ARG\s+(" + NAME + r")", s, re.I)
        if m:
            proj.usage_refs.append(Ref(m.group(1), rel, idx, "dockerfile"))


def _is_compose(name: str) -> bool:
    n = name.lower()
    return bool(re.match(r"^(docker-)?compose([.-][\w.-]+)?\.ya?ml$", n))


def _is_dockerfile(name: str) -> bool:
    n = name.lower()
    return n in ("dockerfile", "containerfile") or n.startswith("dockerfile.") or n.endswith(".dockerfile")


def _git_tracked(root: str) -> set:
    try:
        out = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, timeout=20)
        if out.returncode != 0:
            return set()
        return {os.path.normpath(p) for p in out.stdout.decode("utf-8", "replace").split("\0") if p}
    except (OSError, subprocess.SubprocessError):
        return set()


def scan(root: str, exclude: tuple = ()) -> Project:
    root = os.path.abspath(root)
    proj = Project(root=root)
    tracked = _git_tracked(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.endswith(".egg-info"))
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if any(fnmatch.fnmatch(rel, g) for g in exclude):
                continue
            try:
                if os.path.getsize(full) > MAX_BYTES:
                    continue
            except OSError:
                continue
            ext = os.path.splitext(fn)[1].lower()
            in_workflows = "/.github/workflows/" in "/" + rel and ext in (".yml", ".yaml")
            kind = None
            if is_env_file(fn):
                kind = "env"
            elif _is_compose(fn):
                kind = "compose"
            elif in_workflows:
                kind = "workflow"
            elif _is_dockerfile(fn):
                kind = "dockerfile"
            elif ext in CODE_LANG:
                kind = "code"
            if not kind:
                continue
            try:
                with open(full, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            proj.files_scanned += 1
            if kind == "env":
                ef = parse_dotenv(text, rel, is_example_name(fn))
                ef.tracked = os.path.normpath(rel) in tracked
                proj.env_files.append(ef)
            elif kind == "compose":
                scan_compose(text, rel, proj, root)
            elif kind == "workflow":
                scan_workflow(text, rel, proj)
            elif kind == "dockerfile":
                scan_dockerfile(text, rel, proj)
            else:
                proj.code_refs.extend(scan_code(text, rel, CODE_LANG[ext]))
    return proj
