#!/usr/bin/env bash
# Conferência completa do repositório: um comando, um exit code.
#
# Roda tudo que é verificável por máquina. O que não passa aqui não está pronto —
# não existe "conferi a olho e está bom".
set -uo pipefail
cd "$(dirname "$0")"

S=.claude/skills/spec-json/scripts
SEC=.claude/skills/security-posture/scripts
FM=.claude/skills/flow-mapping/scripts
falhas=0

secao() { printf '\n\033[1m== %s\033[0m\n' "$1"; }
verifica() { if ! "$@"; then falhas=$((falhas+1)); fi; }

secao "1/7 Schema e regras semânticas dos specs de fluxo"
verifica python3 $S/validate_spec.py "$@"

secao "2/7 Mapa de módulos: schema, ids únicos e dependências existentes"
mapfile -t mapas < <(find "${1:-docs}" -name "modules.json" 2>/dev/null)
if [ "${#mapas[@]}" -eq 0 ]; then
  echo "nenhum modules.json — projeto ainda não decomposto em módulos"
else
  for m in "${mapas[@]}"; do verifica python3 $FM/discover_modules.py --validar "$m"; done
fi

secao "3/7 Inventários de pontos de entrada e backlog de jornadas"
mapfile -t estados < <(find "${1:-docs}" -name "analysis-state.json" 2>/dev/null)
if [ "${#estados[@]}" -eq 0 ]; then
  echo "nenhum analysis-state.json — projeto ainda não planejado (/re-plan)"
else
  for e in "${estados[@]}"; do
    verifica python3 $FM/plan_analysis.py --validar-inventarios "$(dirname "$e")"
    verifica python3 $FM/plan_analysis.py --validar "$e"
  done
fi

secao "4/7 Achados de segurança: schema, códigos ASVS e coerência de categoria"
# Fragmentos primeiro: um parts/*.json quebrado só apareceria na próxima fusão, e o erro
# apontaria para o documento fundido em vez de para o analista que o produziu.
mapfile -t fragmentos < <(find "${1:-docs}" -path "*/security/parts/*.json" 2>/dev/null)
for f in "${fragmentos[@]}"; do
  [ -f "$f" ] || continue
  verifica python3 $SEC/security_report.py "$f" --validar-apenas --parte
done
mapfile -t achados < <(find "${1:-docs}" -name "findings.json" -o -name "*.findings.json" 2>/dev/null)
achados+=(.claude/skills/security-posture/references/example.findings.json)
encontrados=0
for f in "${achados[@]}"; do
  [ -f "$f" ] || continue
  encontrados=$((encontrados+1))
  verifica python3 $SEC/security_report.py "$f" --validar-apenas
done
[ "$encontrados" -eq 0 ] && echo "nenhum arquivo de achados — nada a validar"

secao "5/7 Evidência: âncoras contra o código-fonte analisado"
verifica python3 $S/verify_evidence.py "$@"

secao "6/7 Documentação: diagramas, pareamento, seções e links"
verifica python3 $S/check_docs.py "$@"

secao "7/7 Índices e cobertura por módulo"
verifica python3 $S/index_projects.py --check
verifica python3 $FM/coverage.py --check "${1:-docs}"

if [ "$falhas" -eq 0 ]; then
  printf '\n\033[32mTudo conferido.\033[0m\n'
else
  printf '\n\033[31m%s etapa(s) com falha.\033[0m\n' "$falhas"
fi
exit "$falhas"
