---
name: flow-docs
description: Escrita da documentação em Markdown dos fluxos (docs/sequence/*.md), do índice README e do log de análise. Use ao transformar um spec.json em explicação legível para público técnico e não técnico, ou ao montar/atualizar o índice de fluxos.
---

# Documentação de fluxos

Público-alvo duplo: uma pessoa de negócio precisa entender **o que acontece**; uma pessoa
desenvolvedora precisa conseguir **achar o código**. Os dois cabem no mesmo documento, nessa ordem.

## Onde os arquivos ficam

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

Tudo de um projeto vive sob `docs/<slug>/`. Links dentro do `.md` são relativos:
o spec é `specs/<id>.spec.json`, outro fluxo é `<outro-id>.md`.

## Estrutura obrigatória de `docs/<projeto>/sequence/<id>.md`

Use `references/template.md` como base. Seções, em ordem:

1. `# Fluxo: <Título>` — nome de negócio, não nome de classe.
2. **O que é?** — 2 a 4 frases, linguagem simples, sem jargão. Comece por quem dispara e por quê.
3. **Quando acontece** — gatilho e pré-condições.
4. **Quem participa** — lista dos atores com uma frase cada, explicando o papel (não o tipo técnico).
5. **Passo a passo** — lista numerada, uma frase por passo, na voz ativa. Ramificações como
   sub-itens indentados começando com "Se …". É a seção mais importante: escreva-a como narrativa.
6. **Diagrama** — bloco ```mermaid gerado pelo script (`spec_to_diagram.py`), nunca escrito à mão.
7. **Quando algo dá errado** — caminhos de erro e o que o usuário final percebe.
8. **Onde isso está no código** — tabela `Passo | Arquivo:linha | Símbolo`, alimentada pelos
   `source` do spec. É o que torna o documento verificável.
9. **Regras de negócio observadas** — validações, limites, cálculos, permissões, com citação de código.
10. **O que não foi possível confirmar** — copie `openQuestions`. Nunca omita esta seção;
    se estiver vazia, escreva "Nada pendente."
11. **Relacionados** — links para outros fluxos e para o `spec.json`.

## Regras de escrita

- **Linguagem simples.** Prefira "guarda no banco de dados" a "persiste na camada de repositório".
  Termo técnico inevitável (token, hash, fila) → explique entre parênteses na primeira ocorrência.
- **Voz ativa e sujeito explícito.** "A API verifica se o e-mail já existe", não "é verificado se…".
- **Sem invenção.** Se o spec não tem, o `.md` não tem. Documentação não é o lugar de preencher lacunas.
- **Sem valores sensíveis.** Nunca copie chaves, tokens, senhas ou dados pessoais encontrados no
  código ou em binários; escreva "(credencial omitida)".
- **Concisão.** Um fluxo típico cabe em 60–120 linhas. Se passar muito disso, o fluxo é grande
  demais — divida.

## Índices (gerados, não escritos à mão)

`docs/<projeto>/sequence/README.md` e `docs/README.md` (catálogo de projetos) são produzidos por:

```bash
python3 .claude/skills/spec-json/scripts/index_projects.py
```

O script só reescreve o bloco entre `<!-- BEGIN:auto-index -->` e `<!-- END:auto-index -->`.
Escreva à mão, **fora** dos marcadores, o que a tabela não expressa: escopo analisado, commit,
priorização (o que foi mapeado e o que ficou de fora, e por quê) e como ler os fluxos.
Rode o script sempre que criar, renomear ou remover um spec.

## Log de análise `docs/<projeto>/sequence/ANALISE.md`

Registro honesto do trabalho:
- Escopo: diretórios/artefatos examinados, linguagens e frameworks detectados.
- Método: ferramentas usadas (AST, grep, descompiladores), com versões quando relevante.
- Cobertura: pontos de entrada encontrados × fluxos mapeados (com números).
- **Limitações**: o que não foi analisado e o motivo (binário stripped, ferramenta ausente,
  código gerado, dependência fora do repositório, orçamento de tempo).
- Recomendações de próximos passos.

Nunca deixe cobertura parcial implícita. "Mapeados 12 dos 47 endpoints (os de escrita e
autenticação); os 35 restantes são leituras CRUD simples" é uma frase obrigatória quando é o caso.
