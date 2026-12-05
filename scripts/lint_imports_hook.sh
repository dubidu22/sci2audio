#!/usr/bin/env bash
# The pre-commit hook's layer check (D-46). In the clone it is `uv run lint-imports`, which
# keeps the .venv in step with uv.lock. In a git worktree `uv run` would build a second
# 1.5 GB .venv (#1761), so the worktree uses the clone's .venv with its own src first, the
# way scripts/precheck.sh does.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
if [[ "$(git rev-parse --path-format=absolute --git-dir)" == \
  "$(git rev-parse --path-format=absolute --git-common-dir)" ]]; then
  exec uv run lint-imports
fi
if [[ -x .venv/bin/lint-imports ]]; then
  exec .venv/bin/lint-imports
fi
bin="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")/.venv/bin"
[[ -x "$bin/lint-imports" ]] || { echo "no .venv: run 'uv sync' in the clone first" >&2; exit 2; }
export PYTHONPATH="$PWD/src"
exec "$bin/lint-imports"
