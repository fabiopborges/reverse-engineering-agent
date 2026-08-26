# Protocolo de rastreamento

## Como seguir uma chamada

| Situação | O que fazer |
|---|---|
| Chamada direta a função/método no repo | Abrir e ler o alvo |
| Interface + injeção de dependência (Spring, NestJS, .NET DI) | Localizar a(s) implementação(ões) registrada(s); se houver mais de uma, mapear a do caminho principal e citar as outras em `notes` |
| Herança/override | Usar o tipo concreto do contexto; se indeterminado, marcar `confidence: medium` |
| Reflexão, `eval`, registry dinâmico, plugins | Não adivinhar: registrar em `openQuestions` com o ponto exato |
| Middleware/interceptor/filtro | São passos reais (auth, logging, rate limit) — incluir os que alteram o resultado |
| ORM (`save`, `find`, `create`) | Traduzir para a operação de banco (`INSERT INTO users`), citando o model/entidade |
| Cliente HTTP para outro serviço | Ator `service`/`thirdparty`; label = método + rota |
| Fila/tópico | Ator `queue`; `asynchronous` na publicação. O consumidor é **outro fluxo** — ligar por `relatedFlows` |
| Cache | Ator `cache`; representar hit/miss como `alt` quando o código ramifica |
| Feature flag / config | `alt` quando muda o caminho; citar a chave em `notes` |

## Assíncrono — não confunda com síncrono

- JS/TS: `await` → `synchronous` do ponto de vista do fluxo; promise sem `await`, `.catch()` solto,
  `setTimeout`, `queueMicrotask` → `asynchronous`.
- Java: `@Async`, `CompletableFuture` sem `join()`, `ExecutorService.submit` → `asynchronous`;
  `.get()`/`join()` → volta a ser bloqueante.
- Go: `go f()` → `asynchronous`; canal com recepção → sincroniza, use `par` + `return`.
- Python: `await` → síncrono no fluxo; `asyncio.create_task`, Celery `.delay()` → `asynchronous`.
- Rust: `tokio::spawn` → `asynchronous`; `.await` → síncrono no fluxo.
- Paralelismo real (`Promise.all`, `WaitGroup`, `asyncio.gather`, threads) → fragmento `par`.

## Profundidade e parada

Pare de descer quando:
- chegou à resposta devolvida ao chamador original;
- a chamada sai do repositório (SDK, serviço externo) → vira ator externo;
- a função é utilitária pura (formatação, mapper) → colapse em `self` ou ignore;
- passou de ~5 níveis de profundidade sem sair do processo → registre em `openQuestions`
  e simplifique.

## Erros e resiliência

Procure explicitamente por: `try/catch`, `except`, `rescue`, `recover()`, `if err != nil`,
`Result`/`Option`, error handlers globais, `@ControllerAdvice`, middlewares de erro,
retries (`@Retryable`, `backoff`, `p-retry`), circuit breakers (Resilience4j, Polly),
timeouts e transações (`@Transactional`, `BEGIN/COMMIT/ROLLBACK`).

Cada um desses é conteúdo de primeira classe: `try`, `loop` (retry), `break` (abort),
`errorPaths` ou `notes`. Um fluxo que só descreve o caminho feliz está incompleto.

## Multi-serviço

Quando a chamada atravessa serviços do mesmo monorepo, **continue** o rastreamento no outro
serviço e mantenha os dois como atores distintos. Quando o destino está fora do repositório
analisado, pare e declare a limitação em `provenance.limitations`.

## Ferramentas úteis

```bash
rg -n "padrão" --type ts              # localizar definições e usos
rg -n "func\\s+NomeDaFuncao" -g '!vendor'
git log --oneline -20 -- caminho/     # entender evolução recente do módulo
git grep -n "rota" $(git rev-parse HEAD)
```
Se o ambiente tiver LSP, `ctags`, `tree-sitter`, `semgrep`, `jdeps`, `pyan`, `madge` ou
`go list`, prefira-os a regex para resolver referências.
