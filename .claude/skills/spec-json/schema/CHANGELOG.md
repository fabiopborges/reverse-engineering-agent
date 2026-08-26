# Histórico do schema de spec de fluxo

## 1.1 — 2026-08-26

**Âncora de conteúdo obrigatória.** `message.source.excerpt` passa a ser exigido: o texto exato
da linha citada, gravado no momento da leitura.

Motivo: a promessa central do agente é "evidência acima de plausibilidade", mas até a versão 1.0
nada verificava a evidência. Medição nos 16 specs produzidos: 421 blocos de evidência, **6% com
`symbol`, 0% com `excerpt`**. Sem âncora de conteúdo, o máximo que uma ferramenta consegue afirmar
é "o arquivo existe e tem essa quantidade de linhas" — o que não distingue uma citação correta de
uma inventada. Numa execução real, 12 referências estavam erradas e só foram descobertas à mão.

Com `excerpt`, `verify_evidence.py` distingue quatro situações sem campo adicional:
casa na linha (`OK`), casa em outra linha (`DESLOCADO`, corrigível), não casa com o código mudado
(`DEFASADO`), não casa com o código intacto (`ERRADO` — nasceu errada).

Preferido a um hash porque o trecho é legível e permite **relocalizar** a linha; hash só diz que
divergiu.

Também nesta versão:
- `actors` ganha `maxItems: 9` (o limite de 3 a 7 da skill era só prosa; acima de 9 é erro duro,
  fora da faixa recomendada é aviso).
- `$id` passa a carregar a versão.

**Compatibilidade.** `specVersion` aceita `"1.0"` e `"1.1"`. Em specs 1.0 a falta de `excerpt` é
AVISO agregado, não erro. Os 16 specs existentes permanecem em 1.0 e serão regenerados quando o
pipeline de rastreamento passar a emitir spec diretamente — regenerar é mais barato e mais honesto
que preencher âncoras à mão sobre referências que podem estar erradas.

A exigência de `excerpt` em 1.1 é aplicada pelo validador, não por subschema condicional: um
`if/then` sobre `specVersion` obrigaria a duplicar toda a cadeia de `$defs` (step, message,
fragment, branch) só para trocar um `required`.

## 1.0 — 2026-08-25

Versão inicial. Fluxo como sequência ordenada de passos (mensagem ou fragmento aninhável),
atores tipados, `entrypoint`, `errorPaths`, `openQuestions` e `provenance` com método, confiança,
commit e limitações. Campo `project` obrigatório, com `slug` conferido contra a pasta em `docs/`.
