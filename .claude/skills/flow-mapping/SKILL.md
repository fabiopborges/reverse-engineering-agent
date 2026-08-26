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

## Fase 2 — Pontos de entrada

Um fluxo sempre começa onde algo **externo** toca o sistema. Consulte
`references/entrypoints.md` para o catálogo completo de padrões por linguagem/framework
(anotações, decorators, registros de rota, handlers, jobs, consumers).

Categorias: HTTP/REST · GraphQL · gRPC · CLI · evento de UI · job agendado · consumidor de
fila/tópico · webhook · handler serverless · hook de ciclo de vida (startup/migration) ·
API pública de biblioteca · export de binário.

Registre cada ponto de entrada encontrado com `arquivo:linha` **antes** de rastrear qualquer um.

## Fase 3 — Priorização (obrigatória em repos grandes)

Não rastreie tudo. Ordene por: (1) autenticação/autorização, (2) operações de escrita no domínio
central, (3) integrações externas e pagamentos, (4) leituras críticas, (5) jobs/consumers,
(6) o resto. Documente a lista escolhida **e a deixada de fora** no log de análise —
priorização silenciosa lê como cobertura completa.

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
