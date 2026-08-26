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
    for spec_file in sorted(docs.glob("*/sequence/specs/*.spec.json")):
        try:
            spec = json.loads(spec_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"[ERRO] {spec_file}: JSON inválido ({exc})", file=sys.stderr)
            continue
        slug = spec_file.parts[spec_file.parts.index("docs") + 1] if "docs" in spec_file.parts else "?"
        spec["_file"] = spec_file
        projetos.setdefault(slug, []).append(spec)
    return projetos


def tabela_fluxos(specs: list[dict]) -> str:
    linhas = ["| ID | Fluxo | Domínio | Criticidade | Gatilho | Confiança | Doc | Spec |",
              "|---|---|---|---|---|---|---|---|"]
    for s in sorted(specs, key=lambda x: (x.get("domain") or "", x.get("id", ""))):
        sid = s.get("id", "?")
        linhas.append("| `{id}` | {title} | {dom} | {crit} | {trig} | {conf} | [doc]({id}.md) | [spec](specs/{id}.spec.json) |".format(
            id=sid,
            title=s.get("title", ""),
            dom=s.get("domain", "—"),
            crit=CRIT.get(s.get("criticality", ""), "—"),
            trig=(s.get("trigger") or s.get("entrypoint", {}).get("reference", "—"))[:60],
            conf=CONF.get(s.get("provenance", {}).get("confidence", ""), "—"),
        ))
    return "\n".join(linhas)


def tabela_projetos(projetos: dict[str, list[dict]]) -> str:
    linhas = ["| Projeto | Slug | Linguagens | Fluxos | Última análise | Índice |",
              "|---|---|---|---|---|---|"]
    for slug in sorted(projetos):
        specs = projetos[slug]
        proj = specs[0].get("project", {})
        datas = [s.get("provenance", {}).get("analyzedAt", "") for s in specs]
        langs = sorted({l for s in specs for l in s.get("project", {}).get("languages", [])})
        linhas.append(f"| {proj.get('name', slug)} | `{slug}` | {', '.join(langs) or '—'} | "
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
        if escrever(alvo, tabela_fluxos(specs), f"Fluxos — {nome}", args.check):
            mudancas.append(alvo)
    raiz = docs / "README.md"
    if escrever(raiz, tabela_projetos(projetos), "Projetos analisados", args.check):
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
