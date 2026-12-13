#!/usr/bin/env bash
# Regenerate demo visuals from real runs against the bundled demo app.
set -euo pipefail
unset NO_COLOR
cd "$(dirname "$0")/.."
FORCE_COLOR=1 PYTHONPATH=src python3 -m envdrift examples/demo-app --fail-on never \
  | python3 tools/ansi2svg.py --title "envdrift — examples/demo-app" --prompt "envdrift examples/demo-app" > assets/demo.svg
PYTHONPATH=src python3 -m envdrift examples/demo-app --generate-example \
  | python3 tools/ansi2svg.py --title "envdrift --generate-example" --prompt "envdrift --generate-example" --max-lines 26 > assets/demo-generate.svg
echo "assets regenerated"
