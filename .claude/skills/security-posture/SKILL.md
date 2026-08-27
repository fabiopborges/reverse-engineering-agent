---
name: security-posture
description: Avaliação de postura de segurança sobre código-fonte, binário ou container, mapeada para OWASP Top 10 e ASVS. Use ao procurar falhas de segurança, rastrear dado não confiável até função perigosa, avaliar dependências, ou gerar o security-posture-report.md.
---

# Postura de segurança

Transforma a engenharia reversa já feita em avaliação de segurança **com evidência verificável e
referência normativa**. O produto é um `security-posture-report.md` gerado por script a partir de
um `findings.json` validado — nunca escrito à mão.

## Para que serve

O objetivo não é produzir uma lista de vulnerabilidades. É responder **o que corrigir primeiro,
com evidência que alguém consegue conferir e um custo declarado para cada caminho**. Uma lista
ordenada por severidade nominal não decide sprint; um achado sem `arquivo:linha` verificável não
sobrevive à primeira pergunta do time.

Três coisas que o relatório entrega e que uma varredura genérica não entrega:

| | Como |
|---|---|
| **Prioridade, não inventário** | a matriz ordena por explorabilidade × impacto técnico, e costuma discordar da severidade — um "alto" anônimo e remoto passa na frente de um "crítico" que exige acesso privilegiado |
| **Risco traduzido para o negócio** | `attackerCan` diz o que o atacante consegue fazer neste cliente. "Recuperar a senha de toda a força de trabalho e reutilizá-la nos outros sistemas" — nunca "uso de MD5" |
| **Custo de cada correção** | toda recomendação declara o trade-off: custo operacional, risco de regressão, falso positivo, dado pessoal que o log novo passa a reter |

E o relatório serve três leitores no mesmo documento: painel executivo para quem decide, mapa da
superfície de ataque para quem desenha, evidência com trecho exato para quem corrige.

## O que impede o relatório de mentir

Duas verificações **bloqueiam a geração** — não são avisos:

- **Âncora de evidência.** Cada achado grava o texto exato da linha citada, e `verify_evidence.py`
  confronta com o código do alvo. Distingue citação errada de código que mudou de lugar. Em duas
  avaliações reais, as âncoras que falharam vieram sempre do documento escrito à mão, nunca das
  produzidas por quem leu o arquivo — copie o trecho, não digite de memória.
- **Referência normativa.** Código ASVS inexistente no catálogo, ou incoerente com a categoria
  OWASP declarada, falha a geração.

Uma terceira, que protege quem lê: **varredura de segredo** sobre a documentação, no mesmo passo —
exigir `excerpt` aumenta o risco de transcrever credencial do alvo para dentro do relatório.

## Limite de escopo (não negociável)

Este agente **identifica, evidencia e recomenda correção**. Ele **não** produz prova de conceito
armada, payload funcional, nem passo a passo de exploração. A evidência necessária é a que permite
localizar e corrigir a falha; um relatório de avaliação não é um kit de ataque.

Se o pedido for "escreva o exploit", a resposta é o achado com evidência e a recomendação.

## De onde vem o material

| Fonte | O que ela dá |
|---|---|
| `docs/<slug>/sequence/specs/*.spec.json` | **o grafo de fluxo já pronto**: ponto de entrada → mensagens → banco/fila/terceiro. É o caminho do dado, já rastreado e com evidência |
| código-fonte | os sinais do catálogo ASVS (`data/asvs-catalog.json`, campo `sinais`) |
| `triage.py` / decompilação | binário: símbolos, strings de fronteira, versão de biblioteca embutida |
| `supply_chain.py` | dependências e vulnerabilidades conhecidas |

**Comece pelos specs de fluxo, se existirem.** Eles custaram caro e já respondem "por onde entra o
dado e onde ele para". Um achado que cita `relatedFlow` amarra o risco à jornada de negócio.

## O ciclo

```bash
S=.claude/skills/security-posture/scripts

# 1. dependências (determinístico)
python3 $S/supply_chain.py <raiz-do-alvo> --json /tmp/supply.json

# 2. consultar o requisito certo em vez de citar de memória
python3 $S/asvs_rules.py --owasp A05:2025
python3 $S/asvs_rules.py --nivel 1

# 3. escrever os achados (schema/findings.schema.json)
#    - alvo pequeno: docs/<slug>/security/findings.json direto
#    - vários analistas em paralelo (um por módulo): cada um grava seu FRAGMENTO em
#      docs/<slug>/security/parts/<escopo>.json, com ids prefixados pelo escopo

# 3b. cada analista confere o próprio fragmento (parcial: sem os campos do fundido)
python3 $S/security_report.py docs/<slug>/security/parts/<escopo>.json --validar-apenas --parte

# 3c. fusão determinística — nunca junte JSON à mão
python3 $S/merge_findings.py docs/<slug>/security/parts/ -o docs/<slug>/security/findings.json

# 4. validar: schema + códigos ASVS existentes + coerência categoria×requisito
python3 $S/security_report.py docs/<slug>/security/findings.json --validar-apenas

# 5. verificar as âncoras contra o código analisado
python3 .claude/skills/spec-json/scripts/verify_evidence.py docs/<slug>/security/

# 6. gerar o relatório
python3 $S/security_report.py docs/<slug>/security/findings.json \
        -o docs/<slug>/security/security-posture-report.md
```

Achado com `ERRADO` na verificação de evidência **não entra no relatório**. Achado com código ASVS
inexistente **não entra no relatório**. As duas coisas são erro de execução, não aviso.

## Módulo é o denominador

"33 achados" não diz quanto do sistema foi olhado. Havendo `docs/<slug>/modules.json`, a avaliação
distingue **três** situações, e a terceira é a que some quando ninguém a declara:

| Situação | Como fica registrada |
|---|---|
| avaliado, com achado | `finding.module` |
| avaliado, **sem** achado | `provenance.modulesAssessed` |
| **não avaliado** | `provenance.modulesNotAssessed` com motivo |

Em `findingsVersion: "1.1"` o validador reprova módulo sem situação declarada e módulo que não
existe no mapa. O relatório passa a trazer "N de M módulos avaliados" no painel, uma tabela de
achados por módulo e a lista dos não avaliados no escopo.

Um analista por módulo também é a defesa contra a lacuna mais comum da divisão por domínio: quando
o orçamento acaba, o domínio que costuma ficar sem varredura é **injeção e validação de entrada**.
Dividindo por módulo, cada analista cobre os cinco domínios dentro do seu escopo.

## Regras de conteúdo

**Evidência.** Todo achado carrega `file`, `line` e `excerpt` — o texto exato da linha, copiado na
leitura. Em binário, aponte para o **artefato descompilado em disco** (`decompiled/auth.c:57`) com
`derivedFrom: "decompiled"`, não para um endereço de memória: o arquivo existe e pode ser
reverificado. Para versão lida de string embutida, use `derivedFrom: "strings"` e rebaixe a
`confidence` para `probable`.

**Tradução de risco.** `attackerCan` descreve o que o atacante faz na prática, no negócio do
cliente. "Recuperar a senha em texto claro de toda a força de trabalho e reutilizá-la nos demais
sistemas" — não "uso de MD5". Se a frase serve para qualquer software do mundo, ela está errada.

**Explorabilidade e impacto** são a matriz de decisão, então não podem ser decorativos:

| | Explorabilidade | Impacto técnico |
|---|---|---|
| 5 | anônimo, remoto, ferramenta pronta | execução de código ou comprometimento do ativo |
| 4 | remoto com pré-condição comum | leitura ou escrita ampla em dado sensível |
| 3 | exige credencial válida ou posição de rede | acesso a subconjunto relevante |
| 2 | exige acesso privilegiado ou condição incomum | impacto limitado e contornável |
| 1 | exige controle do host ou condição rara | informação marginal |

**Categoria e requisito precisam concordar.** O validador recusa achado classificado em `A05:2025`
citando requisito que o catálogo mapeia para `A07:2025`. Quando discordar do catálogo, corrija o
catálogo com justificativa — não force o achado.

**Ausência de achado não é ausência de risco.** `provenance.notAssessed` é obrigatório na prática:
o score mede o que foi examinado, e o relatório diz isso em voz alta.

## Recomendações

Mínimo de três, **de naturezas diferentes** — o schema exige:

- `remediation` — elimina a causa. Efetividade alta, esforço alto, atrasa entrega.
- `perimeter` — bloqueia a exploração sem tocar no código. Rápido, mas a falha continua lá.
- `detection` — não impede nada; reduz o tempo até alguém perceber.
- `process` — muda como o time trabalha (SBOM, revisão, contrato com fornecedor).

Cada uma declara o **trade-off**: o que se perde ao adotar. Recomendação sem custo declarado é
conselho, não engenharia. Diga o custo operacional contínuo, o risco de regressão, o falso
positivo que vai bloquear usuário legítimo, o dado pessoal que o log novo passa a reter.

## Referências

- `references/taint-analysis.md` — fontes e sinks por linguagem, protocolo de rastreamento
- `references/asvs-l1-l2.md` — o catálogo em forma legível
- `references/example.findings.json` — exemplo completo (binário), que gera um relatório de 340 linhas
- `data/asvs-catalog.json` — catálogo consultável; **`idsVerified: false`** enquanto os códigos não
  forem conferidos contra o texto oficial. Todo relatório imprime esse estado.
