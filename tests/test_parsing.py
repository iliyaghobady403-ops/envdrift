from envdrift.scanner import parse_dotenv, scan_code, is_example_name, is_env_file


def test_dotenv_basic_quotes_comments_export():
    ef = parse_dotenv('# c\nexport A=1\nB="two words" # trailing\nC=\'x # y\'\nD=plain # comment\nE=\n', ".env")
    assert {k: e.value for k, e in ef.entries.items()} == {"A": "1", "B": "two words", "C": "x # y", "D": "plain", "E": ""}
    assert ef.entries["B"].line == 3


def test_dotenv_multiline_double_quoted():
    ef = parse_dotenv('KEY="-----BEGIN\nabc\n-----END"\nNEXT=1\n')
    assert ef.entries["KEY"].value == "-----BEGIN\nabc\n-----END"
    assert ef.entries["NEXT"].line == 4


def test_dotenv_duplicates_and_malformed():
    ef = parse_dotenv("A=1\nnot a line\nA=2\n")
    assert ef.entries["A"].value == "2"
    assert ef.duplicates == [("A", 3, 1)]
    assert ef.malformed[0][0] == 2


def test_example_name_detection():
    for n in (".env.example", ".env.sample", ".env.template", ".env.dist", "example.env", ".env.local.example"):
        assert is_example_name(n), n
    for n in (".env", ".env.production", ".env.development", ".env.local"):
        assert not is_example_name(n), n
    assert is_env_file("prod.env") and is_env_file(".env.staging") and not is_env_file("environment.py")


def _vars(refs):
    return {r.var: r.has_default for r in refs}


def test_python_patterns():
    src = ('import os\nA = os.environ["A"]\nB = os.getenv("B", "x")\nC = os.environ.get("C")\n'
           'D = env("D", default=3)\nos.environ["SET_ME"] = "1"\n# os.getenv("COMMENTED")\nE = os.getenv("E") or "e"\n')
    v = _vars(scan_code(src, "a.py", "python"))
    assert v == {"A": False, "B": True, "C": False, "D": True, "E": True}


def test_js_patterns_and_destructuring():
    src = ("const a = process.env.API_URL;\nconst b = process.env['TOKEN'] ?? 'dev';\n"
           "const c = import.meta.env.VITE_KEY || 'k';\nconst {\n  DB_URL,\n  PORT = 3000,\n  REDIS: redis\n} = process.env;\n"
           "// process.env.COMMENTED\nconst d = Deno.env.get('DENO_X');\n")
    refs = scan_code(src, "a.ts", "js")
    v = _vars(refs)
    assert v == {"API_URL": False, "TOKEN": True, "VITE_KEY": True, "DB_URL": False, "PORT": True, "REDIS": False, "DENO_X": False}
    assert next(r for r in refs if r.var == "PORT").default == "3000"


def test_other_languages():
    assert _vars(scan_code('x = ENV["A"]\ny = ENV.fetch("B", "d")\nz = ENV.fetch("C")\n', "a.rb", "ruby")) == {"A": False, "B": True, "C": False}
    assert _vars(scan_code('a := os.Getenv("A")\nb, ok := os.LookupEnv("B")\n', "a.go", "go")) == {"A": False, "B": True}
    assert _vars(scan_code('let a = env::var("A").unwrap_or("x".into());\nlet b = env::var("B")?;\n', "a.rs", "rust")) == {"A": True, "B": False}
    assert _vars(scan_code("$a = getenv('A');\n$b = env('B', 'x');\n$c = $_ENV['C'];\n", "a.php", "php")) == {"A": False, "B": True, "C": False}
    assert _vars(scan_code('String a = System.getenv("A");\n', "A.java", "jvm")) == {"A": False}
    assert _vars(scan_code('var a = Environment.GetEnvironmentVariable("A");\n', "a.cs", "dotnet")) == {"A": False}
