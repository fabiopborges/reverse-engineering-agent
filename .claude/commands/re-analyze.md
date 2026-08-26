---
description: Engenharia reversa completa de um projeto — mapeia jornadas, gera specs e documentação em docs/<projeto>/
argument-hint: [caminho do projeto] [--projeto <slug>] [--fluxos N]
---

Faça a engenharia reversa do projeto indicado: **$ARGUMENTS** (vazio = diretório atual).

Siga o procedimento do agente `.claude/agents/reverse-engineer.md`, carregando as skills
`flow-mapping`, `spec-json`, `binary-triage` e `flow-docs` conforme a fase.

**Antes de escrever qualquer arquivo**, defina o slug do projeto (kebab-case do nome do
repositório/diretório, sem acentos e sem sufixos genéricos) ou use o valor de `--projeto`.
Toda a saída vai para `docs/<slug>/sequence/`. Se a pasta já existir, atualize a análise
existente em vez de duplicar — e diga ao usuário o que mudou.

Ordem obrigatória:
1. Reconhecimento (linguagens, frameworks, escala, artefatos compilados, commit atual).
2. Inventário de pontos de entrada com `arquivo:linha` — delegue a `entrypoint-scout` quando
   houver vários serviços/linguagens.
3. Priorização explícita; apresente a lista antes de rastrear se o inventário for maior que o
   orçamento (padrão: 8 fluxos, ou o valor de `--fluxos`).
4. Rastreamento (`flow-tracer` por fluxo; `binary-analyst` se houver binários).
5. Para cada fluxo: escrever `docs/<slug>/sequence/specs/<id>.spec.json` (specVersion `1.1`, com
   `project` preenchido e **`excerpt` em toda `message.source`** — o texto exato da linha citada,
   capturado no momento da leitura) → validar → **verificar evidência** → renderizar diagrama →
   escrever `docs/<slug>/sequence/<id>.md`.
6. `docs/<slug>/sequence/ANALISE.md` (log, cobertura, limitações) e regeneração dos índices:
   `python3 .claude/skills/spec-json/scripts/index_projects.py`

Regras: não modifique o código analisado; toda afirmação com evidência; lacunas em
`openQuestions`; nenhum segredo na saída; declare explicitamente o que ficou de fora.

Ao terminar, rode a conferência completa e reporte a saída literal:

```bash
./check.sh docs/<slug>/
```

Ela roda, nesta ordem: schema e regras semânticas (`--strict` falha em aviso), verificação de
evidência contra o código analisado, conferência da documentação e dos índices. **Fluxo com
veredito `ERRADO` na evidência não está pronto** — a referência nasceu errada e precisa ser
corrigida antes de entregar.
