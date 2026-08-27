---
name: spec-json
description: Formato, schema e ferramentas do spec.json de fluxos (diagramas de sequência). Use ao criar, editar, validar ou renderizar qualquer arquivo *.spec.json, ao gerar diagramas Mermaid/PlantUML a partir de um fluxo mapeado, ou ao decidir como representar loops, condicionais e chamadas assíncronas.
---

# spec.json — contrato de fluxo

Um `spec.json` descreve **uma** jornada de execução de forma estruturada, rastreável até o
código e renderizável sem intervenção humana.

## Regra de ouro: evidência antes de narrativa

Todo passo do fluxo nasce de algo que você **leu** no repositório. Cada mensagem carrega
`source` com `file`, `line` e **`excerpt`** — o texto exato da linha citada, copiado no momento
em que você a leu. `symbol` é recomendado.

**Por que o `excerpt` é obrigatório:** sem ele, a única coisa verificável é que o arquivo existe
e tem aquela quantidade de linhas — o que não distingue uma citação correta de uma inventada.
Com ele, `verify_evidence.py` sabe dizer se a citação está certa, se apenas se moveu, se o código
mudou, ou se nasceu errada. Copiar o trecho custa nada no momento da leitura e é impossível
reconstruir depois.

Quando não há evidência:

- **Nunca invente** um passo plausível.
- Marque `confidence: "medium" | "low"` e explique em `notes`, ou
- registre a lacuna em `openQuestions` e mantenha o fluxo mais curto e correto.

Um spec curto e verdadeiro vale mais que um spec completo e ficcional.

## Schema

Fonte da verdade: `schema/spec.schema.json` (JSON Schema draft 2020-12).
Exemplo completo e comentado: `references/example.spec.json` — leia antes de escrever o primeiro spec.

Estrutura mínima:

```
specVersion "1.2" | id (kebab-case, == nome do arquivo sem .spec.json)
module {id, name}  →  a que módulo do modules.json a jornada pertence (1.2 exige)
crossesModules[]   →  os OUTROS módulos atravessados
title | description | entrypoint{kind,reference,source}
actors[] (>=2)  →  id, name, type
messages[]      →  passos ordenados: mensagem OU { "fragment": {...} }
provenance      →  analyzedAt, method[], confidence, filesExamined[], limitations[]
```

### Tipos de mensagem
| type | quando usar |
|---|---|
| `synchronous` | chamada que bloqueia esperando resposta (HTTP request, query SQL, chamada de método) |
| `asynchronous` | publish em fila, evento, fire-and-forget, `go`/`spawn`/promise não aguardada |
| `return` | resposta de volta ao chamador (inclui status HTTP e valores retornados) |
| `self` | processamento interno do próprio ator (validação, cálculo, hash). `from` deve ser igual a `to` |
| `create` / `destroy` | criação/encerramento de participante (worker, conexão, sessão) |

### Fragmentos
`alt` (if/else, switch), `opt` (if sem else), `loop` (for/while/map/retry), `par` (paralelismo real:
threads, goroutines, `Promise.all`), `break` (early return/exceção que encerra), `critical` (seção
crítica/lock), `try` (try-catch — renderiza como `critical`).

Cada fragmento tem `branches[]`; use `condition: "else"` para o ramo padrão de um `alt`.
Fragmentos aninham livremente (um `branch.messages` aceita outros fragmentos).

### Módulo e propriedade da jornada

A jornada pertence ao módulo do seu **ponto de entrada**; os demais módulos que ela atravessa vão
em `crossesModules`. É a regra de desempate que impede o mesmo fluxo de ser rastreado duas vezes,
uma de cada lado da fronteira — o erro clássico de dividir a análise por módulo. O validador
reprova `module.id` que não existe no `modules.json` e acusa dois specs com o mesmo ponto de
entrada em módulos diferentes.

### Atores
Um ator = um participante do diagrama, não um arquivo. Agrupe: `UserController` +
`UserService` + `UserValidator` normalmente são **um** ator "API de Usuários", a menos que a
fronteira entre eles seja o ponto do fluxo. Tipos: `user`, `external`, `frontend`, `service`,
`module`, `database`, `cache`, `queue`, `filesystem`, `scheduler`, `thirdparty`, `binary`, `unknown`.

Regra de granularidade: **entre 3 e 7 atores, entre 5 e 25 passos**. Passou disso, o fluxo é
grande demais — quebre em dois specs e ligue-os por `relatedFlows`.

## Ferramentas (use-as, não simule)

```bash
S=.claude/skills/spec-json/scripts

# conferência completa: schema, evidência, documentação e índices — um exit code
./check.sh [docs/<projeto>/]

# validar: schema + regras semânticas (atores órfãos, refs quebradas, self mal formado,
# evidência ausente, slug ≠ pasta). Sem argumento, varre docs/ inteiro.
python3 $S/validate_spec.py
python3 $S/validate_spec.py --strict docs/<projeto>/          # avisos falham

# verificar a evidência contra o código analisado (exige project.root na máquina)
python3 $S/verify_evidence.py docs/<projeto>/
python3 $S/verify_evidence.py --fix-lines docs/<projeto>/     # reancora linhas deslocadas

# conferir a documentação: diagrama × spec, pareamento, seções e links
python3 $S/check_docs.py --fix docs/<projeto>/

# renderizar diagrama (NUNCA escreva Mermaid à mão)
python3 $S/spec_to_diagram.py docs/<projeto>/sequence/specs/<id>.spec.json
python3 $S/spec_to_diagram.py --format plantuml <spec>

# regerar os índices (catálogo de projetos + índice de fluxos) a partir dos specs
python3 $S/index_projects.py            # escreve só entre <!-- BEGIN:auto-index --> e END
python3 $S/index_projects.py --check    # falha se algum índice estiver defasado
```

`index_projects.py` é idempotente e preserva todo o texto escrito à mão fora dos marcadores —
nunca edite as tabelas de índice na mão.

O validador funciona sem dependências; se `jsonschema` estiver instalado, usa validação
completa de schema automaticamente.

Fluxo obrigatório ao escrever um spec:
**escrever → validar → verificar evidência → renderizar → colar o diagrama no `.md`**.

Nenhum spec é considerado pronto antes de sair `OK`/`AVISO` no validador (nunca `ERRO`) **e**
sem nenhum `ERRADO` na verificação de evidência.

### Vereditos da verificação de evidência

| Veredito | O que significa | O que fazer |
|---|---|---|
| `OK` | a âncora casa com a linha citada | nada |
| `DESLOCADO` | a âncora está em outra linha do mesmo arquivo | `--fix-lines` reancora sozinho |
| `DEFASADO` | a âncora sumiu e o commit do alvo mudou | reanalisar o fluxo, ou registrar a defasagem |
| `ERRADO` | a âncora sumiu e o commit é o mesmo | a citação nasceu errada — abrir o arquivo e corrigir |
| `SEM_ANCORA` | `source` sem `excerpt` | só tolerado em specVersion 1.0 |
| `PULADO` | o projeto analisado não está nesta máquina | verificação é etapa local; declarar no `ANALISE.md` |

## Nomenclatura e local

Cada projeto analisado tem sua própria pasta em `docs/`, e os artefatos ficam todos dentro dela:

```
docs/
  README.md                                catálogo de todos os projetos analisados (gerado)
  <projeto>/
    sequence/
      README.md                            índice dos fluxos do projeto (gerado)
      ANALISE.md                           log: escopo, método, cobertura, limitações
      <id>.md                              documentação legível de cada fluxo
      binarios.md                          inventário de artefatos compilados (se houver)
      specs/
        <id>.spec.json                     fluxo estruturado, validável e renderizável
```

- `id` em kebab-case, sem acento, descrevendo a jornada de negócio (`criacao-usuario`,
  `login-oauth`, `processamento-pagamento`), não a classe (`user-controller` ❌).
- `project.slug` **deve** ser igual ao nome da pasta em `docs/` — o validador falha se divergir.
- O `id` deve ser igual ao nome do arquivo sem `.spec.json`.

### Campo `project` (obrigatório)

```json
"project": {
  "name": "Acme Identity API",
  "slug": "acme-identity-api",
  "root": "/home/fabio/projetos/acme-identity",
  "repository": "git@github.com:acme/identity.git",
  "commit": "a1b2c3d",
  "languages": ["TypeScript", "Node.js", "Express", "PostgreSQL"]
}
```

Regra do slug: kebab-case derivado do nome do repositório/diretório analisado, sem acentos e sem
sufixos genéricos (`-main`, `-master`, `-repo`). O mesmo slug em uma nova análise **atualiza** a
pasta existente em vez de criar outra.
