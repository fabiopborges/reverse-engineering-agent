# Fluxo: {Título de negócio}

> Projeto: **{Projeto}** · Spec: [`specs/{id}.spec.json`](specs/{id}.spec.json) · Domínio: {domínio} · Criticidade: {alta/média/baixa} · Confiança da análise: {alta/média/baixa}

## O que é?
{2–4 frases em linguagem simples: quem dispara, o que o sistema faz, qual o resultado.}

## Quando acontece
- **Gatilho:** {ex.: o usuário clica em "Cadastrar"}
- **Ponto de entrada:** `{POST /api/users}` — `{arquivo:linha}`
- **Pré-condições:** {ou "nenhuma"}
- **Resultado esperado:** {pós-condições}

## Quem participa
| Participante | Papel |
|---|---|
| **{Cliente}** | {navegador da pessoa usuária} |
| **{API Backend}** | {recebe, valida e coordena} |
| **{Banco de dados}** | {guarda os dados} |

## Passo a passo
1. {Passo em voz ativa.}
2. {Passo.}
3. A API verifica {condição}.
   - Se {condição verdadeira}: {resultado} e o fluxo termina.
   - Caso contrário: segue para o passo 4.
4. {Passo.}

## Diagrama
```mermaid
{gerado por: python3 .claude/skills/spec-json/scripts/spec_to_diagram.py docs/{projeto}/sequence/specs/{id}.spec.json}
```

## Quando algo dá errado
| Situação | O que o sistema faz | O que a pessoa usuária vê |
|---|---|---|
| {e-mail duplicado} | {não grava nada} | {mensagem "e-mail já cadastrado"} |

## Onde isso está no código
| Passo | Arquivo | Símbolo |
|---|---|---|
| 1 | `src/api/routes/users.ts:42` | `createUserHandler` |

## Regras de negócio observadas
- {Regra} — `arquivo:linha`

## O que não foi possível confirmar
- {lacuna} — {motivo}

(Se não houver nada: "Nada pendente.")

## Relacionados
- [{Outro fluxo}](outro-fluxo.md)
