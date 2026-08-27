---
name: flow-mapping
description: Método para mapear pontos de entrada e rastrear fluxos de execução em código-fonte de qualquer linguagem (Java, Python, JS/TS, C#, Go, Ruby, PHP, C/C++, Rust, Swift, SQL, shell). Use ao analisar um repositório desconhecido, localizar rotas/comandos/jobs/consumers, seguir cadeias de chamadas entre módulos, ou decidir quais fluxos priorizar.
---

# Mapeamento de fluxos

Objetivo: sair de "um repositório desconhecido" para "lista priorizada de jornadas, cada uma
rastreada do ponto de entrada até o efeito final (banco, fila, resposta, arquivo)".

## Fase 1 — Reconhecimento (barato, sempre primeiro)

1. **Manifestos antes de código.** `package.json`, `pom.xml`, `build.gradle*`, `requirements.txt`,
   `pyproject.toml`, `go.mod`, `Gemfile`, `composer.json`, `Cargo.toml`, `*.csproj`, `CMakeLists.txt`,
   `Dockerfile`, `docker-compose.yml`, `*.tf`, charts Helm. Eles revelam linguagem, framework,
   dependências externas (banco, fila, cache) e como o processo sobe.
2. **Forma do repositório.** Monolito, monorepo, microsserviços? `find . -name 'package.json' -not -path '*/node_modules/*'`
   e equivalentes revelam múltiplos serviços.
3. **Documentação existente.** `README`, `docs/`, ADRs, OpenAPI/Swagger, `.proto`, coleções Postman.
   Um `openapi.yaml` entrega a lista de pontos de entrada de graça — mas **confirme no código**,
   docs envelhecem.
4. **Escala.** Conte arquivos por linguagem. Isso define orçamento: repo grande exige priorização
   explícita e documentada.

## Fase 1.5 — Decomposição em módulos (obrigatória acima de ~5 pontos de entrada por área)

Sem saber quantos módulos existem, não há como declarar o que ficou de fora — e a cobertura por
fluxo passa a medir um denominador desconhecido.

1. **Rode a descoberta determinística.** Ela lê os manifestos e devolve candidatos com
   `arquivo:linha` e `excerpt` copiado do arquivo:

   ```bash
   python3 .claude/skills/flow-mapping/scripts/discover_modules.py <raiz> --json docs/<slug>/modules.json
   ```

2. **Confirme abrindo arquivo** (ou delegue ao subagente `module-scout`). Catálogo de fronteiras
   por ecossistema e as armadilhas conhecidas: `references/modules.md`.

3. **Sem fronteira detectada é resposta válida.** Monólito organizado por camada devolve
   `boundaryFound: false`; a decomposição por domínio sai da Fase 2, a partir dos pontos de
   entrada — nunca de `controllers/`, `services/`, `models/`.

4. **Valide.** O mapa entra no `check.sh` como qualquer outro artefato:

   ```bash
   python3 .claude/skills/flow-mapping/scripts/discover_modules.py --validar docs/<slug>/modules.json
   ```

O `modules.json` é a chave de organização do resto: o inventário de pontos de entrada é feito
**por módulo**, a cota de jornadas é **por módulo**, e a cobertura é declarada **por módulo**.

## Fase 2 — Pontos de entrada

Um fluxo sempre começa onde algo **externo** toca o sistema. Consulte
`references/entrypoints.md` para o catálogo completo de padrões por linguagem/framework
(anotações, decorators, registros de rota, handlers, jobs, consumers).

Categorias: HTTP/REST · GraphQL · gRPC · CLI · evento de UI · job agendado · consumidor de
fila/tópico · webhook · handler serverless · hook de ciclo de vida (startup/migration) ·
API pública de biblioteca · export de binário.

Registre cada ponto de entrada encontrado com `arquivo:linha` **antes** de rastrear qualquer um.
Havendo `modules.json`, varra **um módulo por vez** e registre a qual módulo cada ponto de entrada
pertence: é o que permite declarar cobertura por módulo em vez de um número global sem denominador.

## Fase 3 — Priorização (obrigatória em repos grandes)

Não rastreie tudo. A ordem é: (1) autenticação/autorização, (2) escrita no domínio central,
(3) integrações externas e pagamentos, (4) leituras críticas, (5) jobs/consumers, (6) o resto.

Essa ordem deixou de ser prosa: quem inventaria classifica cada ponto de entrada em `category`
(`auth` · `domain-write` · `integration` · `read` · `job` · `util`), e o planejador ordena,
aplica cota por módulo e corta no teto — **escrevendo o motivo de cada exclusão**:

```bash
python3 .claude/skills/flow-mapping/scripts/plan_analysis.py docs/<slug>/ [--cota 4] [--teto 40]
```

Ele grava `analysis-state.json`: orçamento, backlog ordenado, o que já foi rastreado e o que
ficou de fora com motivo. É o que permite **fechar a sessão e retomar** — antes, o inventário
morria com o contexto.

Duas regras de julgamento que o script não faz por você:

- **Jornada ≠ ponto de entrada.** Rota + task que ela dispara + consumer que a recebe são **uma**
  jornada. Funda os candidatos, liste todos os `entrypoints` e registre `mergedFrom`.
- **Jornada que cruza módulos pertence ao módulo do seu ponto de entrada**, e registra os demais
  em `crossesModules`. Sem essa regra, o mesmo fluxo é rastreado duas vezes em dois módulos —
  o erro clássico deste desenho. O validador reprova o mesmo ponto de entrada em duas jornadas ativas.

Priorização silenciosa lê como cobertura completa: o que fica de fora vai para o log **em número**.

## Fase 4 — Rastreamento de um fluxo

Protocolo detalhado (incl. assíncrono, DI, herança, reflexão): `references/tracing.md`.

Resumo do laço:

1. Abra o handler do ponto de entrada e leia-o **inteiro**.
2. Para cada chamada que sai dele, classifique: `self` (lógica interna), outro módulo do mesmo
   processo, ou **fronteira** (HTTP, SQL, fila, cache, filesystem, SDK de terceiro).
3. Fronteiras são sempre uma mensagem no spec. Chamadas internas só viram mensagem se cruzarem
   um ator distinto; senão, colapse em um `self` descritivo.
4. Ramificações (`if`/`switch`/`try`) que mudam o resultado observável viram `alt`/`opt`/`try`.
   Guard clauses que só retornam erro viram `alt` com ramo curto ou entram em `errorPaths`.
5. Repetições sobre coleções viram `loop` — anote **sobre o quê** itera.
6. Pare quando: chegar à resposta ao chamador, sair do repositório (registre como ator
   `external`/`thirdparty`), ou atingir profundidade ~5 níveis (registre em `openQuestions`).

Anote `arquivo:linha` a cada passo enquanto lê — reconstruir evidência depois custa mais caro.

## Fase 5 — Conferência

Antes de escrever o spec, verifique:

- [ ] Existe um caminho de erro documentado? (fluxo só com caminho feliz costuma estar incompleto)
- [ ] Toda escrita em banco/fila/arquivo aparece?
- [ ] Autenticação/autorização aparece, ou foi confirmado que o endpoint é público?
- [ ] Cada mensagem tem `source`?
- [ ] O que não foi possível resolver está em `openQuestions`?

## Anti-padrões

- **Espelhar a árvore de chamadas.** O diagrama é a jornada de negócio, não o call graph.
- **Confiar no nome.** `validateUser()` pode fazer I/O. Abra a função.
- **Ignorar o assíncrono.** `await` ausente, `.then()` solto, `@Async`, goroutine sem join
  mudam a semântica: são `asynchronous`, não `synchronous`.
- **Parar no service.** Se o repositório monta SQL, a query é o passo interessante — não `save()`.
