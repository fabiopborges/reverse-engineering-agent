---
description: Mapeia os módulos do projeto e suas fronteiras, com evidência — sem rastrear fluxo nenhum
argument-hint: [caminho do projeto] [--projeto <slug>]
---

Mapeie os **módulos** do projeto indicado: **$ARGUMENTS** (vazio = diretório atual).

É a etapa mais barata da análise e a que decide todas as seguintes: sem saber quantos módulos
existem, não há como declarar o que ficou de fora. **Não rastreie fluxo aqui.**

1. Defina o slug do projeto (kebab-case do diretório, sem acentos nem sufixo genérico) ou use
   `--projeto`. Se `docs/<slug>/` já existir, atualize o mapa em vez de duplicar.

2. Rode a descoberta determinística:

   ```bash
   python3 .claude/skills/flow-mapping/scripts/discover_modules.py <raiz> --json docs/<slug>/modules.json
   ```

3. Acione o subagente `module-scout` para confirmar as fronteiras abrindo os arquivos, nomear no
   vocabulário do negócio, atribuir criticidade e completar `dependsOn`. Em projeto grande, um
   scout por grupo de módulos, em paralelo.

4. Confira e reporte a saída literal:

   ```bash
   python3 .claude/skills/flow-mapping/scripts/discover_modules.py --validar docs/<slug>/modules.json
   python3 .claude/skills/spec-json/scripts/verify_evidence.py docs/<slug>/
   ```

5. Apresente ao usuário: quantos módulos, quais são, quem depende de quem, o que ficou em
   `unassigned` e por quê. Se **nenhuma fronteira** foi detectada, diga isso na primeira linha —
   monólito por camada não vira "módulo Controllers". Proponha então decomposição por domínio a
   partir dos pontos de entrada, deixando claro que ela só se confirma no inventário.

Regras: somente leitura sobre o alvo; toda fronteira com `arquivo:linha` e `excerpt` copiado do
arquivo; nenhum diretório com código fica fora do mapa sem motivo escrito.
