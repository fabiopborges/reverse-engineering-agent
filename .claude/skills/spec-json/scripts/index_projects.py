#!/usr/bin/env python3
"""Gera os índices a partir dos spec.json — catálogo de projetos e índice por projeto.

Uso:
    python3 index_projects.py                 # varre docs/ e regenera os índices
    python3 index_projects.py --check         # não escreve; falha se algo estiver defasado

Escreve apenas dentro de marcadores, preservando o texto escrito à mão:

    <!-- BEGIN:auto-index -->
    ...tabela gerada...
    <!-- END:auto-index -->

Arquivos gerados/atualizados:
    docs/README.md                          catálogo de todos os projetos analisados
    docs/<slug>/sequence/README.md          índice dos fluxos daquele projeto
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

BEGIN, END = "<!-- BEGIN:auto-index -->", "<!-- END:auto-index -->"

CRIT = {"critical": "crítica", "high": "alta", "medium": "média", "low": "baixa"}
CONF = {"high": "alta", "medium": "média", "low": "baixa"}


def load_specs(docs: pathlib.Path) -> dict[str, list[dict]]:
    projetos: dict[str, list[dict]] = {}
    # rglob, e não um glob de profundidade fixa: com o layout por módulo os specs vivem em
    # docs/<slug>/sequence/<modulo>/specs/. O glob antigo os ignorava EM SILÊNCIO — o spec
    # existia, ninguém conferia e o índice não o mencionava.
    for spec_file in sorted(docs.rglob("*.spec.json")):
        try:
            spec = json.loads(spec_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"[ERRO] {spec_file}: JSON inválido ({exc})", file=sys.stderr)
            continue
        slug = spec_file.parts[spec_file.parts.index("docs") + 1] if "docs" in spec_file.parts else "?"
        spec["_file"] = spec_file
        # Caminhos relativos ao README do projeto: com o layout por módulo o doc não está
        # ao lado do índice, e link fixo "<id>.md" quebraria.
        sequence = spec_file.parent.parent
        while sequence.name != "sequence" and sequence.parent != sequence:
            sequence = sequence.parent
        base = spec_file.parent.parent
        ident = spec_file.name.removesuffix(".spec.json")
        try:
            prefixo = base.relative_to(sequence).as_posix()
        except ValueError:
            prefixo = ""
        prefixo = "" if prefixo in (".", "") else prefixo + "/"
        spec["_doc"] = f"{prefixo}{ident}.md"
        spec["_spec"] = f"{prefixo}specs/{ident}.spec.json"
        projetos.setdefault(slug, []).append(spec)
    return projetos


CABECALHO = ("| ID | Fluxo | Criticidade | Gatilho | Confiança | Doc | Spec |\n"
             "|---|---|---|---|---|---|---|")
# Sem agrupamento por módulo, `domain` é a única classificação que o spec carrega —
# some da tabela agrupada (onde o módulo já diz isso) e fica onde ainda informa.
CABECALHO_COM_DOMINIO = ("| ID | Fluxo | Domínio | Criticidade | Gatilho | Confiança | Doc | Spec |\n"
                         "|---|---|---|---|---|---|---|---|")


def _linha(s: dict, com_dominio: bool = False) -> str:
    dom = "{dom} | ".format(dom=s.get("domain", "—")) if com_dominio else ""
    return ("| `{id}` | {title} | " + dom + "{crit} | {trig} | {conf} | [doc]({doc}) | [spec]({spec}) |").format(
        id=s.get("id", "?"),
        title=s.get("title", ""),
        crit=CRIT.get(s.get("criticality", ""), "—"),
        trig=(s.get("trigger") or s.get("entrypoint", {}).get("reference", "—"))[:60],
        conf=CONF.get(s.get("provenance", {}).get("confidence", ""), "—"),
        doc=s.get("_doc", f"{s.get('id')}.md"),
        spec=s.get("_spec", f"specs/{s.get('id')}.spec.json"),
    )


def tabela_fluxos(specs: list[dict], modulos: dict[str, dict] | None = None) -> str:
    """Índice agrupado por módulo — a mesma dimensão em que a cobertura é declarada.

    Sem módulo declarado em nenhum spec, cai numa tabela única: projeto sem fronteira
    de módulo não ganha subtítulo inventado.
    """
    por_modulo: dict[str, list[dict]] = {}
    for s in specs:
        por_modulo.setdefault((s.get("module") or {}).get("id") or "", []).append(s)

    if list(por_modulo) == [""]:
        return "\n".join([CABECALHO_COM_DOMINIO] + [_linha(s, True) for s in
                                        sorted(specs, key=lambda x: (x.get("domain") or "", x.get("id", "")))])

    linhas: list[str] = []
    for mid in sorted(k for k in por_modulo if k):
        nome = ((modulos or {}).get(mid) or {}).get("name", mid)
        itens = sorted(por_modulo[mid], key=lambda x: x.get("id", ""))
        linhas.append(f"### {nome} (`{mid}`) — {len(itens)} fluxo(s)")
        linhas.append("")
        linhas.append(CABECALHO)
        linhas += [_linha(s) for s in itens]
        linhas.append("")
    if por_modulo.get(""):
        itens = sorted(por_modulo[""], key=lambda x: x.get("id", ""))
        linhas += [f"### Sem módulo declarado — {len(itens)} fluxo(s)", "",
                   "Fluxos que não apontam para nenhum módulo do `modules.json`: não contam para a "
                   "cobertura de módulo nenhum.", "", CABECALHO_COM_DOMINIO]
        linhas += [_linha(s, True) for s in itens]
        linhas.append("")

    if modulos:
        vazios = sorted(set(modulos) - {k for k in por_modulo if k})
        if vazios:
            linhas += [f"### Módulos sem nenhum fluxo — {len(vazios)} de {len(modulos)}", "",
                       "Declarados aqui porque um índice que só lista o que foi feito lê como "
                       "cobertura completa.", "",
                       "| Módulo | id | Caminho |", "|---|---|---|"]
            for mid in vazios:
                m = modulos[mid]
                linhas.append(f"| {m.get('name', mid)} | `{mid}` | `{(m.get('paths') or ['—'])[0]}` |")
            linhas.append("")
    return "\n".join(linhas).rstrip()


def carregar_modulos(docs: pathlib.Path, slug: str) -> dict[str, dict]:
    arq = docs / slug / "modules.json"
    if not arq.is_file():
        return {}
    try:
        return {m["id"]: m for m in json.loads(arq.read_text(encoding="utf-8")).get("modules", [])}
    except (OSError, json.JSONDecodeError, KeyError):
        return {}


def tabela_projetos(projetos: dict[str, list[dict]], docs: pathlib.Path) -> str:
    linhas = ["| Projeto | Slug | Linguagens | Módulos | Com fluxo | Fluxos | Última análise | Índice |",
              "|---|---|---|---|---|---|---|---|"]
    for slug in sorted(projetos):
        specs = projetos[slug]
        proj = specs[0].get("project", {})
        datas = [s.get("provenance", {}).get("analyzedAt", "") for s in specs]
        langs = sorted({l for s in specs for l in s.get("project", {}).get("languages", [])})
        modulos = carregar_modulos(docs, slug)
        com_fluxo = {(s.get("module") or {}).get("id") for s in specs} - {None}
        # "8 fluxos" sem denominador não diz nada. Com módulos, diz 8 fluxos em 4 de 12.
        cobertura = f"{len(com_fluxo)} de {len(modulos)}" if modulos else "—"
        linhas.append(f"| {proj.get('name', slug)} | `{slug}` | {', '.join(langs) or '—'} | "
                      f"{len(modulos) or '—'} | {cobertura} | "
                      f"{len(specs)} | {max(datas) if datas else '—'} | "
                      f"[abrir]({slug}/sequence/README.md) |")
    return "\n".join(linhas)


def escrever(path: pathlib.Path, corpo: str, titulo: str, check: bool) -> bool:
    """Substitui o bloco entre marcadores; cria o arquivo se não existir. True = mudou."""
    bloco = f"{BEGIN}\n{corpo}\n{END}"
    if path.exists():
        atual = path.read_text(encoding="utf-8")
        if BEGIN in atual and END in atual:
            head, resto = atual.split(BEGIN, 1)
            _, tail = resto.split(END, 1)
            novo = head + bloco + tail
        else:
            novo = atual.rstrip() + "\n\n" + bloco + "\n"
    else:
        novo = f"# {titulo}\n\n{bloco}\n"
    mudou = (not path.exists()) or novo != path.read_text(encoding="utf-8")
    if mudou and not check:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(novo, encoding="utf-8")
    return mudou


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("docs", nargs="?", default="docs")
    ap.add_argument("--check", action="store_true", help="apenas verifica se está atualizado")
    args = ap.parse_args()

    docs = pathlib.Path(args.docs)
    if not docs.is_dir():
        print(f"diretório não encontrado: {docs}", file=sys.stderr)
        return 1

    projetos = load_specs(docs)
    if not projetos:
        print(f"nenhum spec em {docs}/*/sequence/specs/", file=sys.stderr)
        return 1

    mudancas = []
    for slug, specs in projetos.items():
        alvo = docs / slug / "sequence" / "README.md"
        nome = specs[0].get("project", {}).get("name", slug)
        if escrever(alvo, tabela_fluxos(specs, carregar_modulos(docs, slug)), f"Fluxos — {nome}", args.check):
            mudancas.append(alvo)
    raiz = docs / "README.md"
    if escrever(raiz, tabela_projetos(projetos, docs), "Projetos analisados", args.check):
        mudancas.append(raiz)

    total = sum(len(v) for v in projetos.values())
    print(f"{len(projetos)} projeto(s), {total} fluxo(s).")
    if args.check:
        for m in mudancas:
            print(f"[DEFASADO] {m}")
        return 1 if mudancas else 0
    for m in mudancas:
        print(f"[atualizado] {m}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
