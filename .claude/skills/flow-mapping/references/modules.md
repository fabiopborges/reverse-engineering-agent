# Catálogo de fronteiras de módulo por ecossistema

Use como fonte de padrões. `discover_modules.py` já extrai o que está abaixo automaticamente —
esta referência serve para **conferir o que o script propôs** e para os casos que ele não cobre.

Princípio: **fronteira é o que o projeto declara**, não o que a árvore de diretórios sugere.
Manifesto localiza; leitura confirma.

## .NET / C#

- `*.sln` — `Project("{GUID}") = "Nome", "caminho\Nome.csproj", "{GUID}"`. É a lista oficial.
- `*.csproj` / `*.fsproj` / `*.vbproj` — um projeto é um assembly é um módulo.
- `<ProjectReference Include="..\Outro\Outro.csproj" />` — **grafo de dependência de graça**,
  determinístico. Em .NET esta é a informação mais valiosa do mapa: resolver dependência lendo
  código custa caro, e aqui ela está escrita.
- `services.AddScoped<IFoo, Foo>()` em `Program.cs`/`Startup.cs` — não é fronteira de módulo, mas é
  o que o rastreador precisa depois para ir de interface a implementação (Fase 3).
- Ruído comum: projetos `*.Tests`, `*.Contracts`, `*.Shared`, `*.Common` raramente têm jornada
  própria. Confirme e mova para `unassigned` quando for o caso.

## Java / Kotlin

- Maven: `<modules><module>sub</module></modules>` no `pom.xml` agregador, recursivo.
- Gradle: `include ':a:b'` em `settings.gradle(.kts)`; `implementation project(':outro')` dá o
  `dependsOn`.
- Pacote raiz (`com.empresa.cobranca`) costuma indicar o domínio quando não há multi-módulo.

## JavaScript / TypeScript

- `workspaces` no `package.json` raiz, `pnpm-workspace.yaml`, `lerna.json`, `nx.json`, `turbo.json`.
- Dependência interna: nome do pacote aparecendo em `dependencies` de outro pacote do workspace.
- `apps/*` + `packages/*` é a convenção de fato: `apps` são módulos com superfície, `packages` são
  bibliotecas compartilhadas.
- Next.js: `app/(grupo)/` e `src/features/*` marcam fronteira de feature sem manifesto — confiança
  média, precisa de confirmação.

## Python

- Django: entradas de `INSTALLED_APPS` que resolvem para diretório local. **Cuidado:** quase nunca
  é uma lista literal — o comum é `INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS`.
  Varra toda lista `*_APPS`.
- `pyproject.toml` / `setup.py` em subdiretório: pacote distribuível é módulo.
- FastAPI/Flask: `APIRouter`/`Blueprint` por arquivo marcam fronteira funcional sem manifesto.

## Go

- `go.mod` por diretório (multi-módulo) e `cmd/<binário>` — cada binário é uma fronteira.
- `internal/<dominio>` é o padrão idiomático de módulo interno.

## Ruby / PHP

- Rails engines (`engines/*`, `lib/<nome>/engine.rb`); `app/<dominio>` em layouts modernos.
- Laravel: módulos por pacote em `packages/*` ou convenção `app/Domains/*`.

## Infra como fronteira

- `docker-compose.y*ml`: cada serviço com `build.context` próprio é um processo separável.
- Helm charts, `k8s/*.yaml`, Terraform module — indicam unidade de deploy, que costuma coincidir
  com módulo, mas **não sempre**: monólito em um container continua sendo um container só.

## Quando não há fronteira

Layout por camada (`controllers/`, `services/`, `models/`, `repositories/`) **não é decomposição
em módulos** — agrupa por tipo técnico, e nenhuma jornada de negócio vive dentro de uma dessas
pastas. Nesse caso:

1. `boundaryFound: false`, `modules: []`, camadas listadas em `unassigned`.
2. A decomposição sai do **inventário de pontos de entrada**: rotas com prefixo comum
   (`/api/billing/*`), consumers do mesmo tópico, jobs do mesmo agendador, tabelas do mesmo
   agregado. Isso é Fase 2, não Fase 1.5.
3. O módulo assim inferido nasce com `kind: "inferido"` e confiança no máximo `medium`.

Módulo inventado é pior que módulo ausente: ele dá ao resto do pipeline uma decomposição que não
corresponde a jornada nenhuma, e a cobertura por módulo passa a medir ficção.

## Armadilhas

| Sintoma | O que costuma ser |
|---|---|
| 56 projetos no `.sln`, 20 chamados `*.Contracts`/`*.Shared` | ~30 módulos de negócio, o resto é biblioteca |
| Um "módulo" sem rota, job, consumer nem CLI | biblioteca interna — `unassigned` |
| Dois módulos que sempre mudam juntos | provavelmente um só; registre em `notes` |
| Módulo que só existe no compose, sem código próprio | infraestrutura de terceiro (banco, broker) — ator, não módulo |
| Diretório oculto (`.claude`, `.github/actions`) com código | é código de aplicação; oculto não é motivo para sumir do mapa |
