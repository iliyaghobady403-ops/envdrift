# Contributing to envdrift

Thanks for helping make envdrift better! 🎉

## Development setup

~~~bash
git clone https://github.com/iliyaghobady403-ops/envdrift.git
cd envdrift
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
~~~

The runtime has **zero third-party dependencies** — please keep it that way. `pytest` is only a dev dependency.

## Adding a rule

1. Add the rule to `RULES` in `rules.py`, implement it in `analyze()`.
2. Keep it deterministic and offline in unit tests.
3. Add a positive **and** a negative test in `tests/`.
4. If it is user-visible, extend the fixtures in `examples/` and regenerate the demo with `./tools/make_assets.sh`.

## Pull requests

- One logical change per PR, with tests.
- Run `pytest -q` before pushing.
- Be kind in reviews. By contributing you agree your work is released under the MIT license.
