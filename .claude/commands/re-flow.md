---
description: Mapeia um único fluxo/jornada ponta a ponta e gera seu spec.json + documentação
argument-hint: <descrição do fluxo, rota ou símbolo> [--projeto <slug>]
---

Mapeie **um** fluxo: $ARGUMENTS

Determine o slug do projeto (ou use `--projeto`); se já houver análise em `docs/<slug>/`,
reaproveite o contexto dela (atores, convenções de nome, fluxos relacionados) em vez de recomeçar.

1. Localize o ponto de entrada correspondente (`flow-mapping` → `references/entrypoints.md`).
   Se a descrição casar com mais de um, liste os candidatos e escolha o mais provável,
   informando a escolha.
2. Rastreie ponta a ponta seguindo `flow-mapping/references/tracing.md` — inclua o caminho de
   erro, não só o feliz.
3. Escreva `docs/<slug>/sequence/specs/<id>.spec.json` em specVersion `1.1`, com `project`
   preenchido e **`excerpt` em toda `message.source`** (skill `spec-json`).
4. Valide e verifique a evidência:
   `python3 .claude/skills/spec-json/scripts/validate_spec.py --strict docs/<slug>/`
   `python3 .claude/skills/spec-json/scripts/verify_evidence.py docs/<slug>/`
5. Renderize: `python3 .claude/skills/spec-json/scripts/spec_to_diagram.py docs/<slug>/sequence/specs/<id>.spec.json`
6. Escreva `docs/<slug>/sequence/<id>.md` (skill `flow-docs`) com o diagrama gerado.
7. Regere os índices: `python3 .claude/skills/spec-json/scripts/index_projects.py`

Cada passo do spec precisa de `source` com `arquivo:linha` **e `excerpt`** — sem a âncora de
conteúdo a citação não é verificável, e o validador falha. O que não for confirmável vai em
`openQuestions` — não invente.
