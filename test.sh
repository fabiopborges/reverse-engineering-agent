#!/usr/bin/env bash
# Testes das ferramentas determinísticas — o que confere as análises também precisa ser conferido.
#
# `check.sh` confere uma ANÁLISE (specs, evidência, docs, índices).
# `test.sh`  confere as FERRAMENTAS que fazem essa conferência.
set -uo pipefail
cd "$(dirname "$0")"

PY=python3
[ -x .venv/bin/python ] && PY=.venv/bin/python

if ! "$PY" -c "import pytest" 2>/dev/null; then
  echo "ERRO: pytest ausente. Instale com: $PY -m pip install -r requirements-dev.txt" >&2
  exit 1
fi

exec "$PY" -m pytest "$@"
