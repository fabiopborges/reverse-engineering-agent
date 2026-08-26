---
description: Valida todos os spec.json, regenera diagramas e confere a consistência da documentação
argument-hint: [projeto ou diretório]
---

Valide os artefatos gerados (padrão: todos os projetos em `docs/`, ou $ARGUMENTS).

1. `./check.sh ${ARGUMENTS:-docs/}` — reporte a saída literal das quatro etapas. Ela substitui
   os passos que antes eram feitos a olho; o que ela não cobre está nos itens 4 e 5.
2. Diagramas defasados: `check_docs.py --fix` regrava o bloco a partir do spec. Não edite
   Mermaid à mão.
3. Pareamento, seções obrigatórias, links e índices já são conferidos pelo `check.sh`. Se
   acusar índice defasado, rode `index_projects.py` sem `--check` para regenerar.
4. Trate os vereditos de evidência, que não são todos iguais:
   - `DESLOCADO` → `verify_evidence.py --fix-lines` reancora sozinho.
   - `DEFASADO` → o alvo mudou desde a análise; reanalise o fluxo ou registre a defasagem.
   - `ERRADO` → a referência nasceu errada; abra o arquivo e corrija a citação.
   - `SEM_ANCORA` em spec 1.0 → esperado; será resolvido quando o fluxo for regerado em 1.1.
5. Leia os avisos de linha (`é só comentário`) e de divergência de nome de ator entre specs —
   nenhum dos dois é erro, mas os dois indicam documentação que envelheceu mal.

Ao final, relate: specs válidos, avisos, diagramas atualizados, inconsistências corrigidas e
pendências. Não afirme "tudo certo" sem ter rodado o validador.
