#!/usr/bin/env bash
# Conferência completa do repositório: um comando, um exit code.
#
# Roda tudo que é verificável por máquina. O que não passa aqui não está pronto —
# não existe "conferi a olho e está bom".
set -uo pipefail
cd "$(dirname "$0")"

S=.claude/skills/spec-json/scripts
falhas=0

secao() { printf '\n\033[1m== %s\033[0m\n' "$1"; }
verifica() { if ! "$@"; then falhas=$((falhas+1)); fi; }

secao "1/4 Schema e regras semânticas dos specs"
verifica python3 $S/validate_spec.py "$@"

secao "2/4 Evidência: âncoras contra o código-fonte analisado"
verifica python3 $S/verify_evidence.py "$@"

secao "3/4 Documentação: diagramas, pareamento, seções e links"
verifica python3 $S/check_docs.py "$@"

secao "4/4 Índices"
verifica python3 $S/index_projects.py --check

if [ "$falhas" -eq 0 ]; then
  printf '\n\033[32mTudo conferido.\033[0m\n'
else
  printf '\n\033[31m%s etapa(s) com falha.\033[0m\n' "$falhas"
fi
exit "$falhas"
