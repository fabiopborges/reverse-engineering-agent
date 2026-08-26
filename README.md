# reverse-engineering-agent

Agente especialista em engenharia reversa para o **Claude Code**: lê código-fonte de múltiplas
linguagens (e binários, quando não há fonte), mapeia as jornadas de execução e entrega, para cada
fluxo, um `spec.json` de diagrama de sequência e uma documentação em Markdown que qualquer pessoa
consegue ler.

## Instalação

```bash
# no repositório que você quer analisar (Linux/macOS)
cp -r /caminho/para/reverse-engineering-agent/.claude .
pip install -r requirements.txt      # jsonschema é obrigatório
```
```powershell
# Windows
Copy-Item -Recurse C:\caminho\reverse-engineering-agent\.claude .
```
Requisito único: Python 3.8+. Os scripts de validação, diagrama e triagem de binários usam
apenas a biblioteca padrão e rodam igual em Windows, Linux e macOS (há também `triage.ps1`
em PowerShell nativo para máquinas Windows sem Python).

Ou abra o Claude Code neste diretório e aponte o alvo com `/re-analyze /caminho/do/projeto`.

## Uso

```
/re-analyze ~/projetos/checkout           # análise completa → docs/checkout/sequence/
/re-analyze ~/projetos/x --fluxos 12      # orçamento explícito
/re-analyze . --projeto legacy-billing    # força o slug do projeto
/re-flow "cadastro de usuário"            # uma jornada só
/re-binary build/libs/app.jar             # artefato compilado
/re-security ~/projetos/checkout           # postura de segurança → OWASP + ASVS
/re-binary app.bin && /re-security app.bin # binário: descompila, depois avalia
/re-validate                               # valida todos os projetos e sincroniza índices
```

## O que é gerado

Um catálogo por projeto, dentro deste repositório — o projeto-alvo não é modificado:

```
docs/
  README.md                         catálogo de projetos (gerado): linguagens, nº de fluxos, data
  checkout-service/
    sequence/
      README.md                     índice dos fluxos (gerado)
      ANALISE.md                    escopo, método, cobertura, limitações
      criacao-usuario.md            o que acontece, quem participa, passo a passo, diagrama,
                                    erros, tabela arquivo:linha, regras de negócio, lacunas
      binarios.md                   inventário de compilados (quando houver)
      specs/
        criacao-usuario.spec.json   fluxo estruturado, validável e renderizável
    security/
      findings.json                 achados com evidência, ASVS e trade-offs
      security-posture-report.md    o relatório de postura (6 seções)
  legacy-billing/
    sequence/…
```

Reanalisar o mesmo projeto atualiza sua pasta. Os índices são **gerados** a partir dos specs
(`index_projects.py`), preservando o texto escrito à mão fora dos marcadores.

## Avaliação de postura de segurança

`/re-security` transforma a engenharia reversa já feita em avaliação acionável, mapeada para
OWASP Top 10 e ASVS. A saída é um único `security-posture-report.md`.

### Para que serve

- **Responder "o que corrigir primeiro", não "o que está errado".** Uma lista de vulnerabilidades
  ordenada por severidade nominal não decide sprint. A matriz ordena por explorabilidade ×
  impacto técnico, e o resultado costuma discordar da severidade — numa execução real, um achado
  "alto" ficou acima de dois críticos porque é anônimo, remoto e sem pré-condição.
- **Servir três públicos no mesmo documento.** Painel executivo com score e criticidade do alvo;
  mapa da superfície de ataque para quem desenha; evidência com `arquivo:linha` e trecho exato
  para quem corrige.
- **Amarrar risco a jornada de negócio.** Cada achado pode citar o fluxo mapeado a que pertence,
  então "export sem escopo de autorização" vira "a jornada de exportação de ciclo entrega dado de
  toda a organização".

### O que o relatório entrega

| Seção | Para quem | O que responde |
|---|---|---|
| 1 · Painel executivo | liderança | qual o tamanho do problema, e o que este software faz |
| 2 · Mapa da superfície de ataque | arquitetura | por onde o dado entra, que controle existe no caminho, qual está quebrado |
| 3 · Descobertas por categoria | engenharia | o que exatamente está errado, com evidência e requisito violado |
| 4 · Matriz de decisão | quem planeja | o que entra na próxima sprint |
| 5 · Recomendações | quem decide | três caminhos com custo declarado: corrigir, mitigar, detectar |
| 6 · Escopo e limitações | todos | o que **não** foi avaliado |

### O que o torna diferente de um scanner

Duas defesas contra invenção, ambas **bloqueantes** — não avisos:

- **Evidência verificável.** Todo achado grava o texto exato da linha citada. `verify_evidence.py`
  confronta isso com o código e distingue citação errada de código que mudou de lugar. Achado que
  não se verifica não entra no relatório. Em duas avaliações reais: 162/162 e 114/114 âncoras
  conferidas — e as que falharam, em ambas, eram do documento escrito à mão, não das produzidas
  pelos agentes que leram o código.
- **Referência normativa conferida.** Citar `ASVS 2.1.1` quando esse requisito não existe manda
  quem for corrigir procurar a exigência errada. O catálogo recusa código inexistente **e**
  incoerência entre categoria OWASP e requisito citado.

Mais três propriedades que vêm de decisão de projeto, não de sorte:

- **Recomendação sem trade-off não passa.** O schema exige o custo declarado — custo operacional
  contínuo, risco de regressão, falso positivo que bloqueia usuário legítimo, dado pessoal que o
  log novo passa a reter.
- **Cobertura é declarada em números.** `notAssessed` é parte do relatório, não rodapé.
- **Versão não fixada não é versão segura.** Uma dependência em faixa (`Django>=4.2,<5.0`) entra
  como *não avaliável*, nunca como limpa — e isso é achado próprio.

### O que ele não faz

- **Não escreve exploit.** Identifica, evidencia e recomenda. A evidência é a que permite localizar
  e corrigir; um laudo de avaliação não é kit de ataque.
- **Não substitui SAST.** Não há motor de taint: o rastreamento fonte→sink é leitura dirigida por
  protocolo, e vale rodar semgrep ou CodeQL em paralelo.
- **Não consulta a rede por padrão.** A base de vulnerabilidades embutida é semente, não feed —
  ausência de aviso não é ausência de risco. `--online` consulta OSV.dev e é opt-in, porque envia
  os nomes das dependências do alvo para um terceiro.
- **Os códigos ASVS ainda não foram conferidos** contra o texto oficial publicado. Todo relatório
  imprime esse estado em destaque.

## Por que este desenho

- **Rastreabilidade obrigatória.** Cada mensagem do spec carrega `source` (`file`, `line`,
  `symbol`) e `confidence`; `provenance` registra método, data e limitações. É o antídoto contra
  documentação plausível e falsa.
- **Ferramentas determinísticas.** Validação, verificação de evidência e renderização são
  scripts, não prosa — o agente não "acha" que o Mermaid está certo, ele gera e compara.
- **Evidência verificável, não apenas declarada.** Cada mensagem grava o texto exato da linha
  citada; `verify_evidence.py` confronta isso com o código-fonte e distingue citação errada de
  código que mudou de lugar. Sem essa âncora, "evidência com arquivo:linha" é convenção de
  redação, não propriedade verificada.
- **Multiplataforma de verdade.** A triagem de binários (`triage.py`) parseia ELF, PE/.NET,
  Mach-O, JAR/APK, `.class`, `.pyc` e wasm com a stdlib do Python, sem depender de `file`,
  `readelf`, `objdump` ou `strings` — a saída é idêntica em Windows, Linux e macOS.
- **Subagentes com contexto isolado.** Varredura e rastreamento acontecem em agentes separados
  que devolvem conclusões estruturadas, não despejos de arquivo.
- **Skills com carregamento progressivo.** Catálogos longos (padrões por framework, toolchain de
  descompilação) só entram no contexto quando a fase exige.
- **Honestidade sobre cobertura.** Priorização, lacunas e limitações são seções obrigatórias.
- **Um catálogo, não uma pilha.** Cada projeto tem seu diretório; o campo `project` no spec e a
  checagem slug × pasta impedem que análises se misturem.
- **Segurança apoiada na engenharia reversa, não paralela a ela.** O `spec.json` de um fluxo já é
  o caminho do dado; a avaliação parte dele. Achados herdam a mesma âncora de evidência e são
  verificados contra o código — achado que não se verifica não entra no relatório, e código ASVS
  inexistente falha a geração.

## Linguagens e formatos cobertos

Java/Kotlin/Scala · Python · JavaScript/TypeScript (Node, React, Angular, Vue, Next) · C#/.NET ·
Go · Ruby · PHP · C/C++ · Rust · Swift/Objective-C · SQL (procedures, triggers) · shell/infra.
Binários: `.jar`/`.class`/`.apk`, `.dll`/`.exe`/.NET, ELF/PE/Mach-O, `.so`/`.dylib`, `.pyc`,
`.wasm`, Electron `.asar`, firmware.

## Uso responsável

Análise **estática por padrão** — nenhum binário do alvo é executado sem autorização explícita.
Analise apenas artefatos que você tenha direito de analisar. Segredos encontrados nunca são
transcritos na documentação.

## Estrutura

Veja [CLAUDE.md](CLAUDE.md) para a arquitetura, o contrato de saída e as regras do agente.

## Contribuindo

Contribuições são bem-vindas. Leia [CONTRIBUTING.md](CONTRIBUTING.md) antes de abrir o primeiro
Pull Request: ele traz o fluxo de trabalho, um exemplo completo de contribuição e o Acordo de
Licença de Contribuição (CLA), cujo aceite é verificado automaticamente a cada PR.

Dois pontos que economizam retrabalho:

- **`./check.sh` é o gate.** Nenhum PR é incorporado com ele falhando.
- **`docs/` não é versionado.** As análises descrevem sistemas de terceiros e ficam na máquina de
  quem analisou; o produto publicável é o agente.

## Licença

[MIT](LICENSE.md) — Copyright (c) 2026 Fabio Borges.
