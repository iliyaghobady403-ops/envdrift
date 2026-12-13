import json

from envdrift.cli import main


def test_exit_codes(demo, clean, capsys):
    assert main([str(demo), "--no-color"]) == 1
    assert main([str(clean), "--no-color"]) == 0
    assert main([str(demo), "--fail-on", "never"]) == 0
    capsys.readouterr()


def test_json_and_matrix(demo, capsys):
    main([str(demo), "-f", "json"])
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["error"] >= 8
    row = next(r for r in data["matrix"]["rows"] if r["var"] == "SENDGRID_API_KEY")
    assert row["cells"] == ["set", "missing"]


def test_sarif_is_valid_shape(demo, tmp_path):
    out = tmp_path / "r.sarif"
    main([str(demo), "-f", "sarif", "-o", str(out)])
    s = json.loads(out.read_text())
    assert s["version"] == "2.1.0"
    run = s["runs"][0]
    ids = {r["id"] for r in run["tool"]["driver"]["rules"]}
    assert all(r["ruleId"] in ids for r in run["results"])
    assert all(r["locations"][0]["physicalLocation"]["region"]["startLine"] >= 1 for r in run["results"] if "locations" in r)


def test_markdown_pr_comment(demo, capsys):
    main([str(demo), "-f", "markdown"])
    md = capsys.readouterr().out
    assert md.startswith("## 🧭 envdrift report") and "STRIPE_WEBHOOK_SECRET" in md and "Drift matrix" in md


def test_secrets_never_printed(demo, capsys):
    main([str(demo), "--no-color"])
    out = capsys.readouterr().out
    assert "sk_test_51HxQ2mFakeKeyForDemoOnly000000" not in out
    assert "Sup3r-Long-Pr0d-Passw0rd" not in out
    assert "eM2pQ9rS4tU7vW1xY5zA8bC3dE6fG0hJ" not in out


def test_generate_example_roundtrip(demo, capsys):
    out = demo / ".env.example"
    assert main([str(demo), "--generate-example", str(out)]) == 0
    text = out.read_text()
    assert "STRIPE_WEBHOOK_SECRET=" in text and "OPENAI_API_KEY=" in text and "LOG_LEVEL=info" in text
    assert "SG.aK9x" not in text
    from envdrift.rules import analyze
    from envdrift.scanner import scan
    f = analyze(scan(str(demo)))
    assert not [x for x in f if x.rule in ("ED001", "ED002", "ED008")]
    capsys.readouterr()


def test_list_rules(capsys):
    assert main(["--list-rules"]) == 0
    assert capsys.readouterr().out.count("\n") == 19


def test_bad_path(capsys):
    assert main(["/definitely/not/here"]) == 2
