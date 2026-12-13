"""Drift rules: cross-reference code, .env.example, real env files, compose and CI."""
from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import asdict, dataclass

from .scanner import Project

SEVERITY_RANK = {"error": 3, "warning": 2, "note": 1}

RULES = {
    "ED000": ("no-example-file", "error", "Code reads env vars but the repo has no .env.example to document them"),
    "ED001": ("undocumented-required", "error", "Variable required by code is missing from .env.example"),
    "ED002": ("undocumented-optional", "note", "Optional variable (has a default in code) is not documented"),
    "ED003": ("unused-documented", "warning", "Documented variable is never read by code, compose or CI (dead config)"),
    "ED004": ("missing-in-env", "warning", "Documented variable is missing from an environment file"),
    "ED005": ("undocumented-in-env", "warning", "Environment file defines a variable that .env.example does not document"),
    "ED006": ("placeholder-value", "error", "Production-like env file still contains a placeholder value"),
    "ED007": ("localhost-in-prod", "warning", "Production-like env file points at localhost"),
    "ED008": ("secret-in-example", "error", "Example file contains what looks like a real secret"),
    "ED009": ("compose-unset", "error", "docker compose interpolates a variable that is defined nowhere"),
    "ED010": ("test-credential-in-prod", "error", "Production-like env file uses a test-mode credential"),
    "ED011": ("type-mismatch", "warning", "Value does not match the expected type (int / bool / URL)"),
    "ED012": ("duplicate-key", "warning", "Variable is defined twice in the same file; the last one silently wins"),
    "ED013": ("malformed-line", "warning", "Line is not valid KEY=VALUE dotenv syntax"),
    "ED014": ("client-exposed-secret", "error", "Secret-looking variable uses a public client-side prefix and ships to browsers"),
    "ED015": ("debug-in-prod", "warning", "Debug / development mode enabled in a production-like env file"),
    "ED016": ("empty-required", "error", "Variable required by code is empty in a production-like env file"),
    "ED017": ("missing-env-file", "error", "docker compose references an env_file that does not exist"),
    "ED018": ("committed-env-file", "error", "A real env file with values is committed to git"),
}

IMPLICIT = {
    "NODE_ENV", "PORT", "HOST", "HOSTNAME", "TZ", "LANG", "LC_ALL", "PATH", "HOME", "USER", "PWD", "SHELL", "TERM", "CI",
    "PYTHONPATH", "PYTHONUNBUFFERED", "PYTHONDONTWRITEBYTECODE", "PYTHONHASHSEED", "NODE_OPTIONS", "NODE_PATH",
    "DJANGO_SETTINGS_MODULE", "FLASK_APP", "FLASK_ENV", "FLASK_DEBUG", "COMPOSE_PROJECT_NAME", "COMPOSE_FILE",
    "DOCKER_BUILDKIT", "DOCKER_HOST", "GOOGLE_APPLICATION_CREDENTIALS", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "AWS_REGION", "AWS_DEFAULT_REGION", "AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
    "GITHUB_TOKEN", "GITHUB_SHA", "GITHUB_REF", "GITHUB_REPOSITORY", "GITHUB_WORKSPACE", "GITHUB_OUTPUT", "GITHUB_ENV",
    "GITHUB_STEP_SUMMARY", "RUNNER_OS", "VERCEL", "VERCEL_ENV", "VERCEL_URL", "NETLIFY", "RENDER", "FLY_APP_NAME",
    "MODE", "DEV", "PROD", "SSR", "BASE_URL", "NEXT_RUNTIME", "NEXT_PHASE", "RAILS_ENV", "RACK_ENV", "APP_ENV",
    "GOPATH", "GOOS", "GOARCH", "CARGO_PKG_VERSION", "CARGO_PKG_NAME", "CARGO_MANIFEST_DIR", "OUT_DIR", "RUST_LOG",
    "RUST_BACKTRACE", "VIRTUAL_ENV", "JAVA_HOME", "TMPDIR", "TEMP", "TMP", "DEBUG",
}
CLIENT_PREFIXES = ("NEXT_PUBLIC_", "VITE_", "REACT_APP_", "EXPO_PUBLIC_", "NUXT_PUBLIC_", "GATSBY_", "VUE_APP_",
                   "PUBLIC_", "STORYBOOK_")
CLIENT_SECRET = re.compile(r"SECRET|PRIVATE|PASSWORD|PASSWD|SERVICE_ROLE|DATABASE_URL|DB_PASS|DB_URL|ADMIN_KEY|_TOKEN$|SIGNING_KEY")
SECRETISH = re.compile(r"SECRET|PRIVATE|PASSWORD|PASSWD|TOKEN|API_?KEY|ACCESS_KEY|AUTH|CREDENTIAL|DSN|SIGNING|_KEY$|^KEY$")
STRONG_PLACEHOLDER = re.compile(
    r"^(?:change[-_ ]?me|change[-_ ]?this|replace[-_ ]?me|todo|tbd|fixme|x{3,}|\*{3,}|placeholder|dummy|"
    r"your[-_ ].*|.*[-_ ]here|<[^>]*>|\{\{.*\}\}|insert[-_ ].*|put[-_ ].*|fill[-_ ]?me|set[-_ ]?me|n/?a)$", re.I)
WEAK_SECRET = re.compile(r"^(?:secret|password|pass|passwd|123456\d*|1234|12345|admin|test|testing|example|foo|bar|"
                         r"foobar|qwerty|letmein|default|abc123|key|token)$", re.I)
SECRET_VALUE = [
    ("Stripe live key", re.compile(r"\b[sr]k_live_[0-9A-Za-z]{16,}")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[0-9A-Za-z]{30,}|github_pat_[0-9A-Za-z_]{40,})")),
    ("Slack token", re.compile(r"\bxox[abposr]-[0-9A-Za-z-]{10,}")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}")),
    ("OpenAI key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("SendGrid key", re.compile(r"\bSG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
]
TEST_CRED = re.compile(r"^(?:sk|pk|rk)_test_|^rzp_test_|^test_[a-z0-9]{8,}|^sandbox[-_]", re.I)
LOCALHOST = re.compile(r"(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|host\.docker\.internal)", re.I)
URL_CREDS = re.compile(r"^[a-z][a-z0-9+.-]*://[^:/@\s]+:([^@/\s]+)@", re.I)
BOOL = {"true", "false", "1", "0", "yes", "no", "on", "off"}


@dataclass
class Finding:
    rule: str
    severity: str
    var: str
    message: str
    file: str = ""
    line: int = 0
    hint: str = ""

    @property
    def name(self) -> str:
        return RULES[self.rule][0]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["name"] = self.name
        return d


def entropy(s: str) -> float:
    if not s:
        return 0.0
    c = Counter(s)
    return -sum(n / len(s) * math.log2(n / len(s)) for n in c.values())


def looks_secret_value(key: str, value: str) -> str | None:
    if not value or STRONG_PLACEHOLDER.match(value) or WEAK_SECRET.match(value):
        return None
    for label, rx in SECRET_VALUE:
        if rx.search(value):
            return label
    cm = URL_CREDS.match(value)
    if cm:
        pw = cm.group(1)
        if not (STRONG_PLACEHOLDER.match(pw) or WEAK_SECRET.match(pw)) and len(pw) >= 12 and entropy(pw) >= 3.3:
            return "credentials embedded in a URL"
        return None
    if SECRETISH.search(key.upper()) and len(value) >= 24 and entropy(value) >= 3.8 and "://" not in value:
        return "high-entropy secret"
    return None


def expected_type(key: str, example_value: str | None) -> str | None:
    v = (example_value or "").strip()
    if v:
        if re.fullmatch(r"-?\d+", v):
            return "int"
        if v.lower() in ("true", "false"):
            return "bool"
        if re.match(r"^[a-z][a-z0-9+.-]*://", v, re.I):
            return "url"
        return None
    k = key.upper()
    if k == "PORT" or k.endswith("_PORT"):
        return "int"
    if re.search(r"_(URL|URI)$", k):
        return "url"
    if re.search(r"^ENABLE_|_ENABLED$|^IS_|^USE_|^FEATURE_", k):
        return "bool"
    return None


def type_ok(t: str, value: str) -> bool:
    v = value.strip()
    if not v:
        return True
    if t == "int":
        return bool(re.fullmatch(r"-?\d+", v))
    if t == "bool":
        return v.lower() in BOOL
    if t == "url":
        return bool(re.match(r"^[a-z][a-z0-9+.-]*://\S+$", v, re.I))
    return True


def redact_url(value: str) -> str:
    return re.sub(r"(://[^:/@\s]+:)[^@/\s]+@", r"\1****@", value)


def redact(value: str) -> str:
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "…" + "*" * 4


def _layer_base(ef, envs):
    """dotenv convention: .env.<mode> and .env.<mode>.local are loaded on top of .env in the same dir."""
    d = os.path.dirname(ef.path)
    if ef.name == ".env":
        return None
    for other in envs:
        if other.name == ".env" and os.path.dirname(other.path) == d:
            return other
    return None


def analyze(proj: Project, ignore=()) -> list:
    ign = set(ignore)
    out: list = []

    def add(rule, var, msg, file="", line=0, hint="", severity=None):
        if var in ign:
            return
        out.append(Finding(rule, severity or RULES[rule][1], var, msg, file, line, hint))

    examples, envs = proj.examples, proj.real_envs
    documented: dict = {}
    for ex in examples:
        for k, e in ex.entries.items():
            documented.setdefault(k, (ex, e))
    code: dict = {}
    for r in proj.code_refs:
        code.setdefault(r.var, []).append(r)
    compose: dict = {}
    for r in proj.compose_refs:
        compose.setdefault(r.var, []).append(r)
    usage = {r.var for r in proj.usage_refs}
    required = {v for v, refs in code.items() if any(not r.has_default for r in refs)}
    required |= {v for v, refs in compose.items() if any(not r.has_default for r in refs)}
    used = set(code) | set(compose) | usage | set(proj.provided)
    ex_name = examples[0].path if examples else ".env.example"

    # ---- documentation coverage
    if not examples:
        need = sorted(v for v in required if v in code and v not in IMPLICIT and v not in proj.provided)
        if need:
            first = code[need[0]][0]
            add("ED000", need[0], f"{len(need)} variable(s) are required by code but there is no .env.example "
                f"({', '.join(need[:6])}{'…' if len(need) > 6 else ''})", first.file, first.line,
                "run: envdrift --generate-example .env.example")
    else:
        for v in sorted(code):
            if v in documented or v in IMPLICIT or v in proj.provided:
                continue
            refs = code[v]
            r0 = refs[0]
            more = f" (+{len(refs) - 1} more)" if len(refs) > 1 else ""
            if v in required:
                r0 = next(r for r in refs if not r.has_default)
                add("ED001", v, f"{v} is read by code with no default but is missing from {ex_name}",
                    r0.file, r0.line, f"add '{v}=' to {ex_name}{more}")
            else:
                d = f" (default {r0.default!r})" if r0.default is not None else ""
                add("ED002", v, f"{v} has a default in code{d} but is not documented in {ex_name}",
                    r0.file, r0.line, f"document it in {ex_name} so operators know it exists")
        for v, (ex, e) in sorted(documented.items()):
            if v not in used and v not in IMPLICIT:
                add("ED003", v, f"{v} is documented in {ex.path} but nothing reads it", ex.path, e.line,
                    "delete it, or reference it — dead config confuses operators")

    # ---- example hygiene
    for ex in examples:
        for k, e in ex.entries.items():
            label = looks_secret_value(k, e.value)
            if label:
                add("ED008", k, f"{k} in {ex.path} looks like a real {label} ({redact(e.value)})", ex.path, e.line,
                    "replace with an empty value or placeholder and rotate the secret")

    # ---- real env files
    for ef in envs:
        base = _layer_base(ef, envs)
        effective = dict(base.entries) if base else {}
        effective.update(ef.entries)
        if examples:
            for v, (ex, e) in sorted(documented.items()):
                if v not in effective and v not in IMPLICIT:
                    sev = "error" if (v in required and ef.prod_like) else "warning"
                    add("ED004", v, f"{v} is documented but missing from {ef.path}"
                        + (" — code requires it" if v in required else ""), ef.path, 0,
                        f"add {v}= to {ef.path}", severity=sev)
            for k, e in ef.entries.items():
                if k not in documented and k not in IMPLICIT:
                    add("ED005", k, f"{k} is set in {ef.path} but not documented in {ex_name}", ef.path, e.line,
                        f"add {k}= to {ex_name} (or remove it if unused)")
        for k, first, prev in ef.duplicates:
            add("ED012", k, f"{k} is defined twice in {ef.path} (line {prev} and {first}); the last value wins",
                ef.path, first, "keep one definition")
        for ln, text in ef.malformed:
            add("ED013", "", f"Unparseable line in {ef.path}: {text!r}", ef.path, ln, "use KEY=VALUE syntax")
        if ef.tracked and any(e.value for e in ef.entries.values()):
            add("ED018", "", f"{ef.path} contains real values and is committed to git", ef.path, 1,
                "git rm --cached it, add it to .gitignore and rotate any secrets it held")
        for k, e in ef.entries.items():
            val = e.value
            if ef.tracked:
                label = looks_secret_value(k, val)
                if label:
                    add("ED008", k, f"{k} in committed file {ef.path} looks like a real {label} ({redact(val)})",
                        ef.path, e.line, "remove it from git history and rotate it")
            ex = documented.get(k)
            t = expected_type(k, ex[1].value if ex else None)
            if t and not type_ok(t, val):
                add("ED011", k, f"{k}={redact_url(val)[:40]!r} in {ef.path} is not a valid {t}", ef.path, e.line,
                    f"expected a {t}" + (f" like {ex[1].value!r}" if ex and ex[1].value else ""))
            if not ef.prod_like:
                continue
            if not val and k in required:
                add("ED016", k, f"{k} is required by code but empty in {ef.path}", ef.path, e.line, "set a real value")
            elif STRONG_PLACEHOLDER.match(val) or (SECRETISH.search(k.upper()) and WEAK_SECRET.match(val)):
                add("ED006", k, f"{k} in {ef.path} is still a placeholder ({val[:30]!r})", ef.path, e.line,
                    "set the real production value")
            if TEST_CRED.match(val):
                add("ED010", k, f"{k} in {ef.path} is a test-mode credential ({redact(val)})", ef.path, e.line,
                    "use the live key in production")
            if LOCALHOST.search(val):
                add("ED007", k, f"{k} in {ef.path} points at localhost ({redact_url(val)[:60]})", ef.path, e.line,
                    "use the production hostname")
            if (k.upper() in ("DEBUG", "APP_DEBUG", "FLASK_DEBUG", "DJANGO_DEBUG") and val.lower() in ("1", "true", "yes", "on")) \
                    or (k.upper() in ("NODE_ENV", "APP_ENV", "RAILS_ENV", "FLASK_ENV") and val.lower() in ("development", "dev", "local")):
                add("ED015", k, f"{k}={val} in production-like {ef.path}", ef.path, e.line, "disable debug in production")

    # ---- docker compose
    root_env = next((ef for ef in envs if ef.path == ".env"), None)
    defined_any = set(documented) | {k for ef in envs for k in ef.entries}
    for v, refs in sorted(compose.items()):
        if v in defined_any or v in IMPLICIT:
            continue
        hard = [r for r in refs if not r.has_default]
        if not hard:
            continue
        r0 = hard[0]
        if r0.kind == "compose-passthrough":
            add("ED009", v, f"{v} is passed through to the container in {r0.file} but defined nowhere",
                r0.file, r0.line, f"document {v} in {ex_name} or give it a value", severity="warning")
        else:
            add("ED009", v, f"{r0.file} interpolates ${{{v}}} but it is defined nowhere — compose will use an empty string",
                r0.file, r0.line, f"add {v} to {ex_name}/.env or use ${{{v}:?{v} is required}}")
    _ = root_env
    for rel, line, path, exists in proj.compose_env_files:
        if not exists:
            add("ED017", "", f"{rel} loads env_file '{path}' which does not exist — 'docker compose up' will fail",
                rel, line, f"create {path} or mark it 'required: false'")

    # ---- public prefixes
    names = set(code) | set(documented) | {k for ef in envs for k in ef.entries}
    for v in sorted(names):
        up = v.upper()
        for p in CLIENT_PREFIXES:
            if up.startswith(p) and CLIENT_SECRET.search(up[len(p):]):
                loc = code[v][0] if v in code else None
                f, ln = (loc.file, loc.line) if loc else ((documented[v][0].path, documented[v][1].line) if v in documented else ("", 0))
                add("ED014", v, f"{v} uses the public '{p}' prefix — bundlers inline it into client JavaScript", f, ln,
                    f"rename without '{p}' and read it only on the server")
                break

    out.sort(key=lambda f: (-SEVERITY_RANK[f.severity], f.rule, f.file, f.line, f.var))
    return out


def matrix(proj: Project, limit: int = 40):
    """Variables x env files presence matrix (for the drift table)."""
    files = proj.examples + proj.real_envs
    if len(files) < 2:
        return [], []
    names: list = []
    for ef in files:
        for k in ef.entries:
            if k not in names:
                names.append(k)
    rows = []
    for k in names[:limit]:
        cells = []
        for ef in files:
            e = ef.entries.get(k)
            if not e and not ef.is_example:
                base = _layer_base(ef, proj.real_envs)
                e = base.entries.get(k) if base else None
            cells.append("missing" if e is None else ("empty" if not e.value else "set"))
        rows.append((k, cells))
    return [f.path for f in files], rows
