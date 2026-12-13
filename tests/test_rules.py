import json

from envdrift.rules import analyze, entropy, expected_type, looks_secret_value, type_ok
from envdrift.scanner import scan


def rules_of(findings):
    return {f.rule for f in findings}


def by_rule(findings, rule):
    return [f for f in findings if f.rule == rule]


def test_demo_app_catches_every_class_of_drift(demo):
    f = analyze(scan(str(demo)))
    assert {"ED001", "ED002", "ED003", "ED004", "ED006", "ED007", "ED008", "ED009", "ED010", "ED011", "ED012",
            "ED014", "ED015", "ED017"} <= rules_of(f)
    assert {x.var for x in by_rule(f, "ED001")} == {"STRIPE_WEBHOOK_SECRET", "OPENAI_API_KEY"}
    assert [x.var for x in by_rule(f, "ED003")] == ["LEGACY_ANALYTICS_ID"]


def test_clean_project_has_no_findings(clean):
    assert analyze(scan(str(clean))) == []


def test_compose_interpolation_without_default_is_error(demo):
    f = by_rule(analyze(scan(str(demo))), "ED009")
    errs = [x for x in f if x.severity == "error"]
    assert [x.var for x in errs] == ["POSTGRES_PASSWORD"]
    assert all(x.var != "POSTGRES_VERSION" for x in f)  # has :-16 default


def test_missing_in_prod_is_error_only_when_code_requires_it(make):
    root = make({".env.example": "A=\nB=\n", ".env.production": "", "app.py": 'import os\nos.environ["A"]\nos.getenv("B", "1")\n'})
    f = by_rule(analyze(scan(str(root))), "ED004")
    sev = {x.var: x.severity for x in f}
    assert sev == {"A": "error", "B": "warning"}


def test_dotenv_layering_dot_env_satisfies_mode_files(make):
    root = make({".env.example": "A=\nB=\n", ".env": "A=1\nB=2\n", ".env.development": "B=3\n", "app.js": "process.env.A; process.env.B"})
    assert by_rule(analyze(scan(str(root))), "ED004") == []


def test_no_example_file(make):
    root = make({"app.py": 'import os\nos.environ["X"]\nos.environ["Y"]\n'})
    f = analyze(scan(str(root)))
    assert [x.rule for x in f] == ["ED000"] and "2 variable(s)" in f[0].message


def test_ignore_list(demo):
    f = analyze(scan(str(demo)), ignore=["OPENAI_API_KEY"])
    assert all(x.var != "OPENAI_API_KEY" for x in f)


def test_compose_provided_and_ci_usage_count_as_used(make):
    root = make({
        ".env.example": "DEPLOY_TOKEN=\nLOG_FORMAT=json\n",
        ".github/workflows/ci.yml": "jobs:\n  a:\n    env:\n      X: 1\n    steps:\n      - run: echo ${{ secrets.DEPLOY_TOKEN }}\n",
        "docker-compose.yml": "services:\n  app:\n    environment:\n      LOG_FORMAT: ${LOG_FORMAT:-json}\n      LITERAL: yes\n",
    })
    f = analyze(scan(str(root)))
    assert by_rule(f, "ED003") == []


def test_compose_literal_environment_exempts_code_requirement(make):
    root = make({".env.example": "A=\n", "app.py": 'import os\nos.environ["A"]\nos.environ["SET_BY_COMPOSE"]\n',
                 "compose.yaml": "services:\n  app:\n    environment:\n      - SET_BY_COMPOSE=1\n"})
    assert by_rule(analyze(scan(str(root))), "ED001") == []


def test_client_prefix_secret_variants(make):
    root = make({"app.ts": "process.env.VITE_STRIPE_SECRET; process.env.NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY; process.env.REACT_APP_DB_PASSWORD"})
    f = by_rule(analyze(scan(str(root))), "ED014")
    assert {x.var for x in f} == {"VITE_STRIPE_SECRET", "REACT_APP_DB_PASSWORD"}


def test_secret_detection_and_placeholders():
    assert looks_secret_value("STRIPE_KEY", "sk_live_" + "a1B2c3D4e5F6g7H8i9") == "Stripe live key"
    assert looks_secret_value("GH", "ghp_" + "A" * 36) == "GitHub token"
    assert looks_secret_value("AWS_ACCESS_KEY_ID", "AKIA" + "ABCDEFGHIJKLMNOP") == "AWS access key"
    assert looks_secret_value("SESSION_SECRET", "q8Zt2LmVx9Pf4RkWn7Yc1Hd6Js3Ga5Eb") == "high-entropy secret"
    assert looks_secret_value("DATABASE_URL", "postgres://u:K9x!mQ2vL7nR4tW8@db/app") == "credentials embedded in a URL"
    for v in ("", "changeme", "your-api-key-here", "<token>", "xxxx", "postgres://user:password@localhost/app"):
        assert looks_secret_value("API_KEY", v) is None, v
    assert entropy("aaaa") == 0


def test_type_inference():
    assert expected_type("PORT", None) == "int" and expected_type("API_URL", "") == "url"
    assert expected_type("FEATURE_X", None) == "bool" and expected_type("TIMEOUT", "30") == "int"
    assert expected_type("NAME", "bob") is None
    assert type_ok("url", "https://a.b") and not type_ok("url", "a.b:80")
    assert type_ok("bool", "Off") and not type_ok("bool", "maybe") and type_ok("int", "") and not type_ok("int", "3s")


def test_committed_env_file_detected(make):
    import subprocess
    root = make({".env": "API_TOKEN=ghp_" + "B" * 36 + "\n", ".env.example": "API_TOKEN=\n", "a.py": 'import os\nos.environ["API_TOKEN"]'})
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    f = analyze(scan(str(root)))
    assert "ED018" in rules_of(f)
    assert any(x.rule == "ED008" and x.file == ".env" for x in f)


def test_findings_sorted_by_severity(demo):
    f = analyze(scan(str(demo)))
    ranks = [{"error": 3, "warning": 2, "note": 1}[x.severity] for x in f]
    assert ranks == sorted(ranks, reverse=True)
    json.dumps([x.to_dict() for x in f])
