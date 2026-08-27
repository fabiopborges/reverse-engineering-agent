---
description: Engenharia reversa completa de um projeto — mapeia jornadas, gera specs e documentação em docs/<projeto>/
argument-hint: [caminho do projeto] [--projeto <slug>] [--fluxos N] [--resume]
---

Faça a engenharia reversa do projeto indicado: **$ARGUMENTS** (vazio = diretório atual).

**Com `--resume`:** não replaneje do zero. Leia `docs/<slug>/analysis-state.json`, pegue as
jornadas com `status: "pending"` na ordem de `rank` e execute em ondas de 6 a 8. Ao terminar cada
uma, grave `status`, `spec` e `costTokens` no estado. Fechar a sessão no meio é seguro — o backlog
está em disco. Sem `--resume`, siga a ordem completa abaixo.

Siga o procedimento do agente `.claude/agents/reverse-engineer.md`, carregando as skills
`flow-mapping`, `spec-json`, `binary-triage` e `flow-docs` conforme a fase.

**Antes de escrever qualquer arquivo**, defina o slug do projeto (kebab-case do nome do
repositório/diretório, sem acentos e sem sufixos genéricos) ou use o valor de `--projeto`.
Toda a saída vai para `docs/<slug>/sequence/`. Se a pasta já existir, atualize a análise
existente em vez de duplicar — e diga ao usuário o que mudou.

Ordem obrigatória:
1. Reconhecimento (linguagens, frameworks, escala, artefatos compilados, commit atual).
1.5. **Decomposição em módulos** — `discover_modules.py --json docs/<slug>/modules.json`, confirmada
   pelo subagente `module-scout`. Sem esse mapa, "8 fluxos" é numerador sem denominador. Se preferir
   decidir antes de gastar orçamento, rode `/re-modules` sozinho primeiro.
2. Inventário de pontos de entrada com `arquivo:linha`, **um `entrypoint-scout` por módulo** quando
   houver `modules.json` (senão por serviço/linguagem). Registre o módulo de cada ponto de entrada.
3. Planejamento e priorização **por módulo** — `plan_analysis.py docs/<slug>/`, que grava o
   backlog em `analysis-state.json` e imprime a matriz (o que entra, o que fica de fora, custo
   estimado). Em projeto grande, prefira rodar `/re-plan` sozinho antes: é o gate de orçamento.
   Funda as jornadas candidatas que são a mesma jornada (rota + task + consumer), registrando
   `mergedFrom`. Declare a cobertura em número por módulo, incluindo os de zero fluxo.
4. Rastreamento (`flow-tracer` por fluxo; `binary-analyst` se houver binários).
5. Para cada fluxo: escrever `docs/<slug>/sequence/specs/<id>.spec.json` (specVersion `1.1`, com
   `project` preenchido e **`excerpt` em toda `message.source`** — o texto exato da linha citada,
   capturado no momento da leitura) → validar → **verificar evidência** → renderizar diagrama →
   escrever `docs/<slug>/sequence/<id>.md`.
6. Atualize o estado a cada jornada concluída (`status`, `spec`, `costTokens`) — é o que calibra
   a estimativa de custo das próximas.
7. `docs/<slug>/sequence/ANALISE.md` (log, cobertura, limitações) e regeneração dos índices:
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
