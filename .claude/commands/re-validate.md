---
description: Valida todos os spec.json, regenera diagramas e confere a consistência da documentação
argument-hint: [projeto ou diretório]
---

Valide os artefatos gerados (padrão: todos os projetos em `docs/`, ou $ARGUMENTS).

1. `python3 .claude/skills/spec-json/scripts/validate_spec.py --strict ${ARGUMENTS:-docs/}`
   — reporte a saída literal, incluindo avisos. A saída vem agrupada por projeto.
2. Para cada spec, regenere o diagrama com `spec_to_diagram.py` e compare com o bloco ```mermaid
   do `.md` correspondente; atualize o `.md` se estiver defasado.
3. Confira, para cada projeto: existe `.md` para cada spec e vice-versa; o `id` bate com o nome
   do arquivo; `project.slug` bate com a pasta; as seções obrigatórias do template estão
   presentes (incluindo "O que não foi possível confirmar").
   Índices: `python3 .claude/skills/spec-json/scripts/index_projects.py --check` — se acusar
   defasagem, rode sem `--check` para regenerar.
4. Amostre 3 referências `arquivo:linha` por fluxo e confirme que o símbolo citado ainda está lá.
   Divergências indicam documentação defasada — corrija ou registre.

Ao final, relate: specs válidos, avisos, diagramas atualizados, inconsistências corrigidas e
pendências. Não afirme "tudo certo" sem ter rodado o validador.
