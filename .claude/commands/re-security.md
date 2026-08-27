---
description: Avalia a postura de segurança do alvo e gera o security-posture-report.md mapeado para OWASP e ASVS
argument-hint: <caminho do projeto ou binário> [--projeto <slug>] [--online]
---

Avalie a postura de segurança de: $ARGUMENTS

Carregue a skill `security-posture`. Delegue ao subagente `security-analyst`, em paralelo:

- **Havendo `docs/<slug>/modules.json`: um analista por módulo**, em ondas de 6 a 8. É o que
  permite dizer "N de M módulos avaliados" em vez de "33 achados" sem denominador. Cada analista
  cobre os cinco domínios dentro do seu módulo — **inclusive injeção e validação de entrada**,
  que é o domínio que mais escapa quando a divisão é por domínio e o orçamento acaba.
- **Sem mapa de módulos: um por domínio** (autenticação e sessão · autorização e acesso a dado ·
  injeção e validação de entrada · criptografia e segredos · configuração e exposição).

Cada analista grava seu próprio fragmento em `security/parts/<escopo>.json` e prefixa os ids com o
escopo. **Você** escreve `parts/base.json` com `project` e `target` antes de disparar a onda: dois
analistas descrevendo o alvo com palavras diferentes travariam a fusão. A fusão é determinística e
é sua, não deles.

**Limite de escopo:** identificar, evidenciar e recomendar correção. Nada de prova de conceito
armada ou instrução de exploração.

Ordem:

1. **Enquadramento.** Slug do projeto, tipo de alvo (código, binário, container), exposição
   (internet, intranet, local) e — o que define criticidade — quais **ativos** são alcançáveis:
   credencial, dado pessoal, dado financeiro, infraestrutura.
2. **Reaproveite a engenharia reversa.** Se `docs/<slug>/sequence/` existir, os specs de fluxo já
   são o caminho do dado, com evidência verificada. Não recomece do zero; amarre os achados aos
   fluxos com `relatedFlow`. Se não existir e o alvo for grande, considere rodar `/re-analyze`
   antes — a avaliação fica muito melhor com os fluxos mapeados.
3. **Cadeia de suprimentos** (determinístico, barato, faça cedo):
   `python3 .claude/skills/security-posture/scripts/supply_chain.py <raiz> --json /tmp/supply.json`
   Use `--online` **apenas** se o usuário autorizar: envia os nomes das dependências do alvo para
   um terceiro.
4. **Binário sem fonte:** acione `binary-analyst` primeiro. A evidência aponta para o artefato
   descompilado em disco (`decompiled/x.c:57`, `derivedFrom: "decompiled"`), nunca para endereço
   de memória — assim ela continua verificável.
5. **Funda os fragmentos** (determinístico — não junte JSON à mão):
   ```bash
   python3 .claude/skills/security-posture/scripts/merge_findings.py \
           docs/<slug>/security/parts/ -o docs/<slug>/security/findings.json
   ```
   Ele recusa id repetido entre analistas, alvo divergente e fragmentos de rodadas diferentes
   (`commit` ou `catalogVersion` que não batem), e valida o documento fundido antes de gravar.
6. **Valide, verifique, gere:**
   ```bash
   S=.claude/skills/security-posture/scripts
   python3 $S/security_report.py docs/<slug>/security/findings.json --validar-apenas
   python3 .claude/skills/spec-json/scripts/verify_evidence.py docs/<slug>/security/
   python3 $S/security_report.py docs/<slug>/security/findings.json \
           -o docs/<slug>/security/security-posture-report.md
   ```

Regras: não modifique o alvo; não o execute; toda afirmação com `arquivo:linha` e `excerpt`;
nenhum segredo transcrito; o que não foi avaliado vai em `provenance.notAssessed`, e **todo módulo
fica em `modulesAssessed` ou em `modulesNotAssessed` com motivo** — nenhum módulo pode simplesmente
não aparecer.

Ao terminar, reporte a saída literal das etapas, o score obtido e a **cobertura por módulo**
(quantos de quantos foram avaliados, quantos ficaram de fora e por quê) — e diga em voz alta se o
catálogo ASVS ainda está com `idsVerified: false`.
