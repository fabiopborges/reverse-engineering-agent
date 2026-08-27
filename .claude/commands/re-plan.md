---
description: Planeja a análise — inventaria pontos de entrada por módulo e mostra a matriz de cobertura e custo antes de gastar orçamento
argument-hint: [caminho do projeto] [--cota N] [--teto N]
---

Planeje a análise de **$ARGUMENTS** (vazio = diretório atual). **Não rastreie fluxo nenhum aqui.**

Este é o gate de decisão que faltava: você vê o sistema inteiro, o custo estimado e o que fica de
fora **antes** de gastar contexto. Hoje essa escolha é feita às cegas dentro do orçamento do
orquestrador.

1. **Módulos.** Se não existir `docs/<slug>/modules.json`, rode `/re-modules` primeiro.

2. **Inventário por módulo.** Um subagente `entrypoint-scout` por módulo, em paralelo (em ondas de
   6 a 8 em projeto grande — nunca todos de uma vez). Cada scout grava
   `docs/<slug>/entrypoints/<modulo>.json` com `arquivo:linha`, `excerpt` copiado, `category` e
   `criticality`. Módulo já inventariado nesta rodada não é reinventariado.

3. **Backlog e orçamento:**

   ```bash
   python3 .claude/skills/flow-mapping/scripts/plan_analysis.py docs/<slug>/ [--cota N] [--teto N]
   ```

   Grava `docs/<slug>/analysis-state.json` e imprime a matriz módulo × jornadas. Padrão: 4 jornadas
   por módulo, teto de 40.

4. **Agrupe candidatos em jornadas reais.** O planejador cria uma jornada candidata por ponto de
   entrada; fundir é julgamento seu. Rota + task que ela dispara + consumer que a recebe são **uma**
   jornada: edite o item, liste todos os `entrypoints`, registre `mergedFrom` e dê um título de
   negócio. Jornada que cruza módulos **pertence ao módulo do seu ponto de entrada** e registra os
   demais em `crossesModules` — não duplique o mesmo fluxo em dois módulos.

5. **Confira e apresente:**

   ```bash
   python3 .claude/skills/flow-mapping/scripts/plan_analysis.py --validar docs/<slug>/analysis-state.json
   ```

   Mostre ao usuário a matriz, o custo estimado com a **base da estimativa**, os módulos com zero
   jornada e a soma dos motivos de exclusão. Pergunte se ele quer ajustar cota, teto ou prioridade
   antes de rastrear. Prossiga com o padrão se não houver resposta — não bloqueie.

Depois disso, `/re-analyze --resume` executa o backlog em ondas e atualiza o estado. Fechar a
sessão no meio é seguro: o backlog está em disco, não no contexto.
