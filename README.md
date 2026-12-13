<p align="center">
  <img src="assets/banner.svg" alt="envdrift — catch .env drift before it breaks your deploy" width="100%">
</p>

<p align="center">
  <a href="https://github.com/iliyaghobady403-ops/envdrift/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/iliyaghobady403-ops/envdrift/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="Dependencies" src="https://img.shields.io/badge/dependencies-zero-brightgreen">
  <img alt="Rules" src="https://img.shields.io/badge/rules-19-orange">
  <img alt="SARIF" src="https://img.shields.io/badge/SARIF-2.1.0-8A2BE2">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

<h3 align="center">"Works on my machine" is usually a missing environment variable. envdrift finds it before production does.</h3>

**envdrift** is a zero-dependency CLI and GitHub Action that cross-checks **every place an environment variable lives** — your source code (8 languages), `.env.example`, `.env` / `.env.production` / `.env.staging`, `docker-compose.yml`, `Dockerfile` and **GitHub Actions** — and tells you exactly what drifted: variables the code needs that nobody documented, dead config, placeholders and test keys in production, secrets in example files, **service-role keys leaking into client bundles**, compose interpolations that silently become empty strings, and more. Then it can **write a correct `.env.example` for you**.

<p align="center"><img src="assets/demo.svg" alt="envdrift scanning a demo app" width="100%"></p>


Created by [@qyyur](https://t.me/qyyur).

## Why

Most deploy-day outages aren't code bugs — they're config drift:

- A teammate adds `process.env.STRIPE_WEBHOOK_SECRET` and forgets `.env.example` → the next deploy 500s.
- `docker compose` interpolates `${POSTGRES_PASSWORD}`, nobody set it, and compose **quietly substitutes an empty string**.
- `NEXT_PUBLIC_SUPABASE_SERVICE_ROLE_KEY` ships your admin key to every browser.
- `.env.production` still says `changeme`, `sk_test_…` or `localhost`.

Linters check one file. envdrift checks **the relationships between all of them**.

## Features

| | |
|---|---|
| 🔎 **Code-aware** | Finds env reads in Python (`os.environ`, `getenv`, django-environ), JS/TS (`process.env`, destructuring, `import.meta.env`, Deno, Bun), Ruby, Go, Rust (`env!`/`option_env!`), PHP/Laravel, Java/Kotlin and C# — and knows which reads have a **default** |
| 🧭 **Drift matrix** | Variables × env files at a glance: set / empty / missing, with `.env` → `.env.<mode>` layering understood |
| 🐳 **docker compose** | `${VAR}`, `${VAR:-default}`, `${VAR:?err}`, `environment:` pass-through, missing `env_file` |
| ⚙️ **CI-aware** | Variables used via `${{ secrets.X }}` / `vars.X` / `env:` in GitHub Actions count as used |
| 🚨 **Production hygiene** | Placeholders, empty required values, test-mode keys, localhost URLs, `DEBUG=true`, type mismatches (int / bool / URL) |
| 🔐 **Secret hygiene** | Real-looking secrets in `.env.example` (Stripe, GitHub, AWS, OpenAI, Slack, SendGrid, JWT, private keys, entropy), committed `.env` files, secret-looking `NEXT_PUBLIC_` / `VITE_` / `REACT_APP_` variables. **Values are always redacted in output.** |
| ✍️ **Generator** | `--generate-example` writes a commented `.env.example` grouped into required / optional / compose, with the file:line that uses each variable |
| 📤 **CI-native** | Terminal, JSON, Markdown PR comment, SARIF 2.1.0 for GitHub Code Scanning, `--fail-on` gate, pre-commit hook |

## Quick start

~~~bash
pip install git+https://github.com/iliyaghobady403-ops/envdrift.git

envdrift                       # scan the current project
envdrift --generate-example .env.example
envdrift -f markdown > drift.md
envdrift --fail-on warning     # stricter CI gate
~~~

Try it on the bundled demo app:

~~~bash
git clone https://github.com/iliyaghobady403-ops/envdrift && cd envdrift
pip install -e . && envdrift examples/demo-app
~~~

<p align="center"><img src="assets/demo-generate.svg" alt="envdrift generating a .env.example" width="90%"></p>

## GitHub Action

~~~yaml
name: envdrift
on: [pull_request]
permissions:
  contents: read
  security-events: write
jobs:
  envdrift:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: iliyaghobady403-ops/envdrift@v1.0.0
        with:
          fail-on: error
      - uses: github/codeql-action/upload-sarif@v3
        if: always()
        with:
          sarif_file: envdrift.sarif
~~~

The Markdown report is added to the job summary automatically.

## pre-commit

~~~yaml
repos:
  - repo: https://github.com/iliyaghobady403-ops/envdrift
    rev: v1.0.0
    hooks:
      - id: envdrift
~~~

## CLI

~~~text
envdrift [PATH] [-f text|json|markdown|sarif] [-o FILE]
         [--fail-on error|warning|note|never] [--ignore VAR]... [--exclude GLOB]...
         [--generate-example [FILE]] [--no-matrix] [--no-color] [--list-rules]
~~~

`ENVDRIFT_IGNORE="FOO,BAR"` also works. Exit codes: `0` clean, `1` findings at/above `--fail-on`, `2` usage error.

## Rules

| ID | Severity | Rule | Catches |
|---|---|---|---|
| ED000 | error | no-example-file | Code reads env vars but there is no `.env.example` |
| ED001 | error | undocumented-required | Code needs a variable (no default) that `.env.example` lacks |
| ED002 | note | undocumented-optional | Variable with a code default is undocumented |
| ED003 | warning | unused-documented | Documented variable nothing reads (dead config) |
| ED004 | warning / error | missing-in-env | Documented variable missing from an env file (error when code requires it in prod) |
| ED005 | warning | undocumented-in-env | Env file sets a variable the example doesn't know |
| ED006 | error | placeholder-value | `changeme`, `your-key-here`, `<token>`, weak secrets in prod-like files |
| ED007 | warning | localhost-in-prod | `localhost` / `127.0.0.1` in prod-like files |
| ED008 | error | secret-in-example | Real-looking secret in an example or committed env file |
| ED009 | error | compose-unset | Compose interpolation / pass-through defined nowhere |
| ED010 | error | test-credential-in-prod | `sk_test_`, `pk_test_`, `rzp_test_` … in prod-like files |
| ED011 | warning | type-mismatch | Value isn't the int / bool / URL the example implies |
| ED012 | warning | duplicate-key | Same key twice — the last one silently wins |
| ED013 | warning | malformed-line | Not valid dotenv syntax |
| ED014 | error | client-exposed-secret | Secret-looking variable with a public bundler prefix |
| ED015 | warning | debug-in-prod | `DEBUG=true` / `NODE_ENV=development` in prod-like files |
| ED016 | error | empty-required | Required variable is empty in a prod-like file |
| ED017 | error | missing-env-file | Compose `env_file` that doesn't exist |
| ED018 | error | committed-env-file | A real `.env` with values is tracked by git |

"Prod-like" = file name contains `prod`, `staging`, `live` or `release`.

## How it compares

| | envdrift | dotenv-linter | Typical secret scanners |
|---|:-:|:-:|:-:|
| Reads your **source code** to find required vars | ✅ | ❌ | ❌ |
| Compares example ↔ every env file | ✅ | partial | ❌ |
| docker compose + GitHub Actions aware | ✅ | ❌ | ❌ |
| Client-bundle secret prefixes | ✅ | ❌ | ❌ |
| Generates `.env.example` | ✅ | ❌ | ❌ |
| SARIF + Action + pre-commit | ✅ | partial | ✅ |
| Runtime dependencies | **0** | Rust binary | varies |

## Privacy

envdrift runs locally, makes **no network requests**, and never prints secret values (they are redacted as `sk_t…****`).

## Contributing

PRs welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Every rule ships with a positive and a negative test (`pytest -q`).

## License

MIT © Abzarino Security — part of the [Abzarino Security Labs](https://github.com/iliyaghobady403-ops) toolset.

⭐ If envdrift saved you a broken deploy, a star helps other developers find it.

## Creator

Created by [@qyyur](https://t.me/qyyur) · Telegram: https://t.me/qyyur
