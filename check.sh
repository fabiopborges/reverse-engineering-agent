#!/usr/bin/env bash
# Conferência completa do repositório: um comando, um exit code.
#
# Roda tudo que é verificável por máquina. O que não passa aqui não está pronto —
# não existe "conferi a olho e está bom".
set -uo pipefail
cd "$(dirname "$0")"

S=.claude/skills/spec-json/scripts
SEC=.claude/skills/security-posture/scripts
falhas=0

secao() { printf '\n\033[1m== %s\033[0m\n' "$1"; }
verifica() { if ! "$@"; then falhas=$((falhas+1)); fi; }

secao "1/5 Schema e regras semânticas dos specs de fluxo"
verifica python3 $S/validate_spec.py "$@"

secao "2/5 Achados de segurança: schema, códigos ASVS e coerência de categoria"
mapfile -t achados < <(find "${1:-docs}" -name "findings.json" -o -name "*.findings.json" 2>/dev/null)
achados+=(.claude/skills/security-posture/references/example.findings.json)
encontrados=0
for f in "${achados[@]}"; do
  [ -f "$f" ] || continue
  encontrados=$((encontrados+1))
  verifica python3 $SEC/security_report.py "$f" --validar-apenas
done
[ "$encontrados" -eq 0 ] && echo "nenhum arquivo de achados — nada a validar"

secao "3/5 Evidência: âncoras contra o código-fonte analisado"
verifica python3 $S/verify_evidence.py "$@"

secao "4/5 Documentação: diagramas, pareamento, seções e links"
verifica python3 $S/check_docs.py "$@"

secao "5/5 Índices"
verifica python3 $S/index_projects.py --check

if [ "$falhas" -eq 0 ]; then
  printf '\n\033[32mTudo conferido.\033[0m\n'
else
  printf '\n\033[31m%s etapa(s) com falha.\033[0m\n' "$falhas"
fi
exit "$falhas"
