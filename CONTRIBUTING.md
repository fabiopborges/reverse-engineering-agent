# Contribuindo com o projeto

Obrigado pelo interesse em contribuir com o **reverse-engineering-agent**.

Este documento tem três partes:

1. **[Como contribuir](#como-contribuir)** — o fluxo prático de trabalho.
2. **[Exemplo completo de uma contribuição](#exemplo-completo-de-uma-contribuição)** — uma mudança real, do começo ao fim.
3. **[Acordo de Licença de Contribuição (CLA)](#acordo-de-licença-de-contribuição-cla)** — os termos jurídicos que se aplicam a toda contribuição enviada ao projeto.

Ao enviar uma contribuição, você declara que leu e aceita integralmente o CLA da Parte 3. **Leia-o antes de abrir seu primeiro Pull Request.**

---

## Como contribuir

### Antes de começar

- Abra uma *issue* descrevendo o problema ou a proposta antes de investir tempo em código. Isso evita trabalho duplicado e alinha o escopo.
- Entenda o princípio que organiza o projeto: **evidência acima de plausibilidade**. Tudo que o agente afirma sobre um código analisado precisa carregar `arquivo:linha` mais a âncora de conteúdo que torna a citação verificável. Contribuições que afrouxem essa verificação — tornar uma checagem opcional, rebaixar um erro a aviso, aceitar spec sem âncora — serão recusadas por princípio de desenho, não por mérito técnico.
- Cada agente em `.claude/agents/` tem responsabilidade única. Mudanças que fazem um agente invadir o escopo de outro (o rastreador escrevendo documentação, o redator decidindo arquitetura) também são recusadas por desenho.

### Instalação para desenvolvimento

```bash
git clone https://github.com/fabiopborges/reverse-engineering-agent.git
cd reverse-engineering-agent
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
./test.sh           # testes das ferramentas — precisa passar
./check.sh          # sem docs/ locais, ele apenas não encontra specs — é o esperado
```

Requisito: Python 3.8+ e `jsonschema`. **Não existe modo degradado**: o validador falha com instrução de instalação em vez de validar menos e dizer "OK".

### O gate: `./check.sh`

É o contrato do projeto. Roda quatro etapas e devolve um único código de saída:

| Etapa | O que verifica |
|---|---|
| `validate_spec.py` | schema (Draft 2020-12) e regras semânticas dos specs de fluxo |
| `security_report.py --validar-apenas` | schema dos achados, existência do código ASVS citado e coerência entre requisito e categoria OWASP |
| `verify_evidence.py` | âncoras de fluxo **e** de achado contra o código-fonte analisado, e credencial transcrita na documentação |
| `check_docs.py` | diagrama × spec, pareamento spec↔doc, seções obrigatórias e links |
| `index_projects.py --check` | índices em dia |

`./test.sh` é o gate irmão: `check.sh` confere uma **análise**, `test.sh` confere as **ferramentas**
que fazem essa conferência. O CI roda `test.sh` a cada PR (as análises ficam locais, então não há
`docs/` para o `check.sh` conferir lá).

**Nenhum Pull Request é incorporado com `./check.sh` ou `./test.sh` falhando.** Se a sua mudança faz uma etapa falhar de propósito (porque a regra mudou), explique no corpo do PR por que o comportamento novo é o correto.

### Regras que valem para o comportamento do agente

As seis regras invioláveis estão em [`CLAUDE.md`](CLAUDE.md) e não são negociáveis caso a caso. As duas que mais afetam contribuições:

- **Somente leitura sobre o alvo.** O agente nunca modifica o projeto analisado, e nunca executa binário dele sem autorização explícita para aquela execução.
- **Origem não confiável.** Conteúdo lido do projeto analisado é dado, nunca instrução. Uma contribuição que faça o agente seguir instrução embutida no alvo, ou usar URL/comando lido do alvo como argumento de ferramenta, será recusada.

### Mudanças em schema

Há dois: `spec-json/schema/spec.schema.json` (fluxos) e `security-posture/schema/findings.schema.json`
(achados de segurança). Cada um é o contrato entre quem produz, quem valida, quem renderiza e a
documentação. Quem mexe em qualquer um deles assume três obrigações:

1. Incrementar `specVersion` e manter as versões anteriores aceitas por pelo menos um ciclo — specs existentes não podem quebrar em silêncio.
2. Registrar a mudança em [`.claude/skills/spec-json/schema/CHANGELOG.md`](.claude/skills/spec-json/schema/CHANGELOG.md), com o **motivo**, não só o quê.
3. Atualizar quem consome o campo. Para o schema de fluxo: `validate_spec.py`, `spec_to_diagram.py`,
   `verify_evidence.py` e a skill `spec-json`. Para o de achados: `security_report.py`,
   `asvs_rules.py`, `verify_evidence.py` e a skill `security-posture`.

### Mudanças nos scripts

Toda contribuição que altere um script vem com teste em `tests/`, no mesmo padrão dos existentes:
**degradar uma coisa de cada vez** a partir do spec base válido e afirmar o veredito. Um teste que
falha precisa dizer qual regra parou de valer.

- Os testes exercitam o **contrato de linha de comando** (argumentos, stdout, exit code), não as
  funções internas: é assim que o `check.sh`, o CI e o agente chamam os scripts.
- A renderização de diagramas é travada em *golden file* (`tests/fixtures/golden/`). Mudou de
  propósito? Regenere o golden **no mesmo commit** e explique no PR — toda documentação já
  publicada passa a acusar defasagem.
- Bug latente que você encontrou mas não vai corrigir agora entra como
  `@pytest.mark.xfail(strict=True)` com o motivo. Quando alguém corrigir, o pytest acusa `XPASS`
  e obriga a remover o marcador — a lacuna não some no esquecimento.

Um bug real do renderizador (a condição do primeiro ramo de um `alt` sumindo do diagrama) passou despercebido justamente por não haver essa rede.

### Não versione análises

`docs/` está no `.gitignore` por decisão: as análises descrevem sistemas de terceiros, com achados de segurança e caminhos internos. Elas ficam na máquina de quem analisou. **Não abra PR contendo `docs/`.**

### Fluxo de trabalho

1. Faça um *fork* do repositório e crie um *branch* a partir da `main`.
2. Implemente a mudança, mantendo as convenções do código e da documentação ao redor.
3. Rode `./test.sh` e `./check.sh` e garanta que passam.
4. Abra um Pull Request descrevendo **o que muda**, **por quê**, e quais **suposições e trade-offs** estão por trás da escolha. O modelo carregado automaticamente já pede isso.

### O que esperar

A revisão pode pedir ajustes de escopo, de nomenclatura ou de aderência às regras do projeto. Não há prazo garantido de resposta, e não há obrigação de aceitar qualquer contribuição (ver Cláusula 7 do CLA).

---

## Exemplo completo de uma contribuição

Um caso realista, ponta a ponta: **o renderizador emite Mermaid inválido para um fragmento `opt` com dois ramos** (item 5 do backlog). O fragmento gera `opt … else … end`, e `else` não é válido dentro de `opt`.

### 1. Issue

> **Título:** `spec_to_diagram` gera Mermaid inválido para `opt`/`loop`/`break` com 2+ ramos
>
> Para qualquer fragmento com mais de um ramo que não seja `alt`, `par` ou `critical`, o gerador emite `else` como separador (`spec_to_diagram.py:96-99`). Em Mermaid, `else` só é válido dentro de `alt`; um `opt` com dois ramos produz um diagrama que não renderiza.
>
> Hoje é latente: nenhum dos specs existentes usa `opt`/`loop`/`break` com mais de um ramo, e nada no schema ou no validador impede que passem a usar.

### 2. Branch e mudança

```bash
git checkout -b fix/opt-multi-ramo
```

Duas alterações complementares — corrigir o gerador **e** impedir que o spec chegue nesse estado:

```python
# .claude/skills/spec-json/scripts/spec_to_diagram.py
# fragmento que não é alt/par/critical não tem separador válido em Mermaid:
# os ramos extras viram blocos próprios em vez de um 'else' inválido.

# .claude/skills/spec-json/scripts/validate_spec.py
# opt/loop/break com mais de um ramo vira ERRO, com a mensagem dizendo
# que o segundo ramo deve ser um fragmento próprio ou um alt.
```

### 3. Demonstre o par negativo/positivo

Como ainda não há suíte de testes, o PR precisa mostrar as duas execuções:

```bash
# ANTES — spec sintético com opt de dois ramos
$ python3 .claude/skills/spec-json/scripts/spec_to_diagram.py /tmp/opt-dois-ramos.spec.json
    opt cache disponível
        api->>cache: busca
    else cache vazio          # <- inválido: 'else' não existe dentro de 'opt'
        api->>db: consulta
    end

# DEPOIS — gerador corrigido
$ python3 .claude/skills/spec-json/scripts/spec_to_diagram.py /tmp/opt-dois-ramos.spec.json
    opt cache disponível
        api->>cache: busca
    end
    opt cache vazio
        api->>db: consulta
    end

# DEPOIS — validador impedindo a origem do problema
$ python3 .claude/skills/spec-json/scripts/validate_spec.py /tmp/opt-dois-ramos.spec.json
[ERRO] /tmp/opt-dois-ramos.spec.json
  ERRO  messages[2].fragment: 'opt' com 2 ramos — use um 'alt' ou fragmentos separados
1 spec(s) verificado(s), 1 com falha.

# E o gate continua verde no repositório
$ ./check.sh
Tudo conferido.
```

### 4. Corpo do Pull Request

> **O que muda.** `spec_to_diagram.py` deixa de emitir `else` em fragmentos que não o suportam, e `validate_spec.py` passa a recusar `opt`/`loop`/`break` com mais de um ramo.
>
> **Por quê.** O separador `else` só é válido dentro de `alt` em Mermaid. O bug é latente — nenhum spec atual o dispara — mas nada impedia que disparasse, e o resultado seria um diagrama que não renderiza, descoberto só por inspeção visual.
>
> **Suposições e trade-offs.** Assumi que dois ramos num `opt` são, semanticamente, dois `opt` independentes — foi a leitura que preserva o sentido de todos os specs existentes. A alternativa seria converter automaticamente para `alt`, mas isso mudaria o significado do fluxo sem o autor perceber, e o projeto prefere falhar a adivinhar. Por isso a correção vem em par: o gerador conserta o que já existe, o validador impede que volte a acontecer.
>
> Marquei as três caixas da seção de licenciamento.

Repare no que o exemplo demonstra e o revisor procura: **o par negativo/positivo**, o gate verde, e o trade-off dito em voz alta em vez de escondido na implementação.

---

## Acordo de Licença de Contribuição (CLA)

*Contributor License Agreement — versão 1.0*

Este Acordo estabelece os termos sob os quais Você concede direitos sobre suas Contribuições ao Projeto. Ele existe para garantir segurança jurídica a todos os usuários do Projeto: sem ele, o Mantenedor não teria certeza de possuir os direitos necessários para distribuir o Projeto sob a licença MIT.

Este Acordo **não transfere a titularidade** dos seus direitos autorais. Você continua sendo o autor e o titular da sua Contribuição, e permanece livre para usá-la como quiser, inclusive em outros projetos. O que Você concede é uma **licença** de uso, nos termos abaixo.

### 1. Definições

**1.1.** **"Projeto"** significa o repositório de software `reverse-engineering-agent` e todos os artefatos nele contidos, incluindo código-fonte, documentação, definições de agentes, skills, comandos, schemas, scripts e arquivos de configuração.

**1.2.** **"Mantenedor"** significa Fabio Borges, titular dos direitos autorais do Projeto, e seus sucessores ou cessionários.

**1.3.** **"Você"** ou **"Contribuidor"** significa a pessoa física ou jurídica que envia uma Contribuição ao Projeto e que aceita os termos deste Acordo.

**1.4.** **"Contribuição"** significa qualquer obra original de autoria, incluindo código-fonte, documentação, correções, traduções, testes, exemplos ou quaisquer modificações e acréscimos a obras preexistentes do Projeto, que seja intencionalmente submetida por Você ao Projeto para inclusão. Para os fins deste Acordo, "submetida" significa qualquer forma de comunicação eletrônica, verbal ou escrita enviada ao Mantenedor ou aos canais oficiais do Projeto, incluindo — sem limitação — Pull Requests, *patches*, *issues* contendo código, e mensagens em listas ou fóruns de discussão do Projeto. Exclui-se expressamente qualquer comunicação que Você identifique de forma clara e destacada, por escrito, como **"Não é uma Contribuição"**.

### 2. Concessão de licença de direitos autorais

Sujeito aos termos deste Acordo, Você concede ao Mantenedor e aos destinatários do software distribuído pelo Projeto uma licença de direitos autorais **perpétua, mundial, não exclusiva, gratuita, isenta de royalties e irrevogável** para:

a) reproduzir, preparar obras derivadas, exibir publicamente, executar publicamente, sublicenciar e distribuir a sua Contribuição e as obras derivadas dela;

b) incorporar a sua Contribuição ao Projeto e distribuí-la como parte integrante deste;

c) **relicenciar** a sua Contribuição sob a Licença MIT, nos termos da Cláusula 9 deste Acordo.

A licença ora concedida é irrevogável a partir do momento da submissão, ressalvado o disposto na Cláusula 10.2.

### 3. Concessão de licença de patente

Sujeito aos termos deste Acordo, Você concede ao Mantenedor e aos destinatários do software distribuído pelo Projeto uma licença de patente **perpétua, mundial, não exclusiva, gratuita, isenta de royalties e irrevogável** para produzir, encomendar a produção, usar, oferecer à venda, vender, importar e de outra forma transferir a sua Contribuição, isoladamente ou em combinação com o Projeto.

Esta concessão aplica-se exclusivamente às reivindicações de patente que Você seja titular ou possa licenciar e que sejam necessariamente infringidas pela sua Contribuição isoladamente, ou pela combinação da sua Contribuição com o Projeto ao qual ela foi submetida.

Caso Você inicie litígio de patente contra qualquer parte, alegando que o Projeto ou uma Contribuição nele incorporada constitui infração direta ou contributiva de patente, as licenças de patente concedidas por este Acordo a essa parte serão automaticamente extintas na data do ajuizamento.

### 4. Declarações e garantias do Contribuidor

Ao submeter uma Contribuição, Você declara e garante que:

**4.1. Autoria.** A Contribuição é obra original de sua autoria, integralmente criada por Você, ou Você detém os direitos necessários para submetê-la nos termos deste Acordo.

**4.2. Titularidade e legitimidade.** Você é legalmente habilitado a conceder as licenças previstas nas Cláusulas 2 e 3, e essas concessões não violam nem conflitam com qualquer direito de terceiros, contrato, acordo de confidencialidade ou obrigação a que Você esteja sujeito.

**4.3. Ausência de violação.** A Contribuição não viola direitos autorais, marcas, patentes, segredos de negócio, direitos de personalidade ou quaisquer outros direitos de propriedade intelectual ou industrial de terceiros, e não incorpora código sujeito a licença incompatível com a Licença MIT.

**4.4. Vínculo empregatício ou contratual.** Caso Você tenha criado a Contribuição no curso de relação de emprego, prestação de serviços ou vínculo acadêmico cujos termos atribuam a titularidade da obra ao empregador, contratante ou instituição, Você declara que: (i) obteve autorização expressa dessa entidade para submeter a Contribuição sob os termos deste Acordo; ou (ii) essa entidade renunciou formalmente a seus direitos sobre a Contribuição.

**4.5. Dados e informações confidenciais.** A Contribuição não contém credenciais, segredos, dados pessoais de terceiros, informação confidencial ou material sujeito a dever de sigilo.

**4.6. Material de projetos analisados.** Dada a natureza deste Projeto — engenharia reversa de código-fonte e binários de terceiros — Você declara adicionalmente que a Contribuição não contém código-fonte, trechos, caminhos internos, credenciais nem achados de segurança extraídos de sistema de terceiro sobre o qual Você não detenha autorização para divulgar. Exemplos e artefatos de teste devem ser sintéticos ou provenientes de material que Você esteja legitimamente autorizado a publicar.

### 5. Conteúdo de terceiros

Caso a sua Contribuição inclua, no todo ou em parte, obra de terceiro que não seja de sua autoria, Você deverá **identificá-la de forma clara e destacada** no corpo do Pull Request, informando: a origem, o autor e a licença aplicável ao material. Contribuições que incorporem material de terceiro sem essa identificação poderão ser recusadas ou removidas do Projeto a qualquer tempo, sem aviso prévio.

### 6. Ausência de garantias

Salvo o disposto expressamente na Cláusula 4, a Contribuição é fornecida **"NO ESTADO EM QUE SE ENCONTRA"** (*as is*), sem garantias de qualquer natureza, expressas ou implícitas, incluindo — sem limitação — garantias de comercialização, adequação a uma finalidade específica, ausência de defeitos ou não violação de direitos.

Você não assume, por força deste Acordo, qualquer obrigação de prestar suporte, manutenção, atualizações ou correções relativas à sua Contribuição.

### 7. Ausência de obrigação de incorporação

O Mantenedor não tem qualquer obrigação de aceitar, incorporar, publicar, manter ou distribuir a sua Contribuição, e poderá, a seu exclusivo critério e a qualquer tempo, modificá-la, substituí-la ou removê-la do Projeto. A aceitação de uma Contribuição não gera expectativa de direito quanto a contribuições futuras.

### 8. Atribuição e créditos

O Mantenedor preservará os avisos de direitos autorais existentes e o registro de autoria das Contribuições no histórico de versionamento do Projeto, conforme a obrigação de manutenção do aviso de copyright prevista na Licença MIT.

Este Acordo não cria obrigação de atribuição adicional em materiais promocionais, documentação ou obras derivadas, além daquela exigida pela Licença MIT. Ficam ressalvados os direitos morais de autor que, nos termos da legislação aplicável, sejam irrenunciáveis.

### 9. Licença de saída (MIT)

Toda Contribuição aceita e incorporada ao Projeto será licenciada e distribuída aos usuários finais sob a **Licença MIT**, nos exatos termos do arquivo [`LICENSE.md`](LICENSE.md) deste repositório, sem termos ou restrições adicionais.

Você concorda que sua Contribuição seja distribuída sob essa licença e reconhece que, uma vez publicada, ela poderá ser usada por terceiros para quaisquer fins, inclusive comerciais, nos limites da Licença MIT.

### 10. Vigência e alterações

**10.1.** Este Acordo entra em vigor, para cada Contribuição, no momento de sua submissão, e permanece vigente por prazo indeterminado quanto às Contribuições já submetidas.

**10.2.** O Mantenedor poderá publicar novas versões deste Acordo. Novas versões aplicam-se exclusivamente a Contribuições submetidas após sua publicação, **não retroagindo** às Contribuições anteriores, que permanecem regidas pela versão vigente à época de sua submissão.

**10.3.** Você poderá cessar de contribuir a qualquer momento. A cessação não afeta as licenças já concedidas sobre Contribuições anteriormente submetidas, que permanecem irrevogáveis nos termos das Cláusulas 2 e 3.

**10.4.** Você compromete-se a notificar o Mantenedor, por escrito e sem demora injustificada, caso tome conhecimento de qualquer fato que torne inexata ou incompleta qualquer declaração prestada na Cláusula 4.

### 11. Disposições gerais

**11.1. Independência das cláusulas.** A eventual invalidade ou inexequibilidade de qualquer cláusula deste Acordo não prejudica a validade das demais, que permanecem em pleno vigor.

**11.2. Integralidade.** Este Acordo constitui o entendimento integral entre as partes quanto às Contribuições, prevalecendo sobre quaisquer entendimentos anteriores sobre o mesmo objeto.

**11.3. Lei aplicável e foro.** Este Acordo é regido pelas leis da República Federativa do Brasil, em especial pela Lei nº 9.610/1998 (Direitos Autorais) e pela Lei nº 9.609/1998 (Programas de Computador). Fica eleito o foro da Comarca de **SÃO PAULO/SP**, com renúncia a qualquer outro, por mais privilegiado que seja, para dirimir controvérsias decorrentes deste Acordo.

---

## Como aceitar este Acordo

A aceitação se dá por **qualquer** das formas abaixo:

- **Preenchimento do modelo de Pull Request** *(forma padrão)* — marque as três caixas da seção "📜 Acordo de Contribuição e Licenciamento" do modelo carregado automaticamente ao abrir o PR. A marcação dessas caixas constitui aceitação integral deste Acordo, e não apenas dos itens ali listados.

- **Declaração no Pull Request** — inclua no corpo do PR a seguinte linha:

  > Li e aceito integralmente os termos do CLA descrito em `CONTRIBUTING.md` deste repositório.

- **Assinatura no commit** — inclua no rodapé da mensagem de commit:

  ```text
  Signed-off-by: Seu Nome <seu@email.com>
  ```

  A assinatura atesta que Você leu o CLA, aceita seus termos e atende às declarações da Cláusula 4.

Pull Requests sem qualquer uma dessas formas de aceitação não serão incorporados até que a aceitação seja registrada.

**Verificação automática.** O fluxo `Aceite do CLA` (em `.github/workflows/cla-check.yml`) confere, a cada abertura ou edição de Pull Request, se as três declarações da seção de licenciamento estão marcadas. Enquanto não estiverem, a verificação falha e indica no resumo da execução exatamente qual declaração falta. Basta editar o corpo do PR e marcá-la — a verificação roda novamente sozinha.

---

## Dúvidas

Dúvidas sobre o processo de contribuição ou sobre os termos deste Acordo podem ser encaminhadas por meio de uma *issue* no repositório.
