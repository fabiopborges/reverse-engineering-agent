#!/usr/bin/env python3
"""Confere a documentação de fluxos contra os specs — sem julgamento humano.

Substitui três passos de /re-validate que eram feitos a olho:
  1. o bloco ```mermaid do .md corresponde ao que o gerador produz hoje?
  2. existe .md para cada spec e spec para cada .md?
  3. as seções obrigatórias e os links relativos estão lá?

Uso:
    python3 check_docs.py                 # confere docs/
    python3 check_docs.py --fix docs/     # regrava os blocos de diagrama defasados
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import re
import sys

AQUI = pathlib.Path(__file__).resolve().parent
NAO_SAO_FLUXO = {"README.md", "ANALISE.md"}

# Seções que a skill flow-docs declara obrigatórias. Até agora eram conferidas à mão.
SECOES_OBRIGATORIAS = [
    "O que é?",
    "Passo a passo",
    "Diagrama",
    "Quando algo dá errado",
    "Onde isso está no código",
    "O que não foi possível confirmar",
]

BLOCO_MERMAID = re.compile(r"```mermaid\n(.*?)\n```", re.S)
LINK_RELATIVO = re.compile(r"\]\((?!https?:|#)([^)]+)\)")


def carregar_render():
    """Reusa o gerador oficial em vez de reimplementar a renderização."""
    spec = importlib.util.spec_from_file_location("spec_to_diagram", AQUI / "spec_to_diagram.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.render


class Relatorio:
    def __init__(self, alvo: str):
        self.alvo = alvo
        self.erros: list[str] = []
        self.corrigidos: list[str] = []

    def erro(self, msg: str) -> None:
        self.erros.append(msg)

    def render(self) -> str:
        if not self.erros and not self.corrigidos:
            return f"[OK] {self.alvo}"
        status = "ERRO" if self.erros else "CORRIGIDO"
        linhas = [f"[{status}] {self.alvo}"]
        linhas += [f"  ERRO      {m}" for m in self.erros]
        linhas += [f"  CORRIGIDO {m}" for m in self.corrigidos]
        return "\n".join(linhas)


def conferir_fluxo(md: pathlib.Path, spec_path: pathlib.Path, render, corrigir: bool) -> Relatorio:
    rep = Relatorio(str(md))
    texto = md.read_text(encoding="utf-8")

    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        rep.erro(f"spec ilegível: {exc}")
        return rep

    # 1. bloco de diagrama
    m = BLOCO_MERMAID.search(texto)
    if not m:
        rep.erro("nenhum bloco ```mermaid — o diagrama é obrigatório")
    else:
        atual = m.group(1).strip()
        esperado = render(spec, "mermaid").strip()
        if atual != esperado:
            if corrigir:
                texto = texto[: m.start()] + "```mermaid\n" + esperado + "\n```" + texto[m.end():]
                md.write_text(texto, encoding="utf-8")
                rep.corrigidos.append("bloco ```mermaid regravado a partir do spec")
            else:
                rep.erro("bloco ```mermaid defasado em relação ao spec (rode com --fix)")

    # 2. seções obrigatórias
    for sec in SECOES_OBRIGATORIAS:
        if sec not in texto:
            rep.erro(f"seção obrigatória ausente: {sec!r}")

    # 3. links relativos
    for destino in {d.split("#")[0] for d in LINK_RELATIVO.findall(texto) if d.split("#")[0]}:
        if not (md.parent / destino).exists():
            rep.erro(f"link quebrado: {destino}")

    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description="Confere docs de fluxo contra os specs.")
    ap.add_argument("paths", nargs="*", default=["docs"])
    ap.add_argument("--fix", action="store_true", help="regravar blocos de diagrama defasados")
    args = ap.parse_args()

    render = carregar_render()
    raizes = [pathlib.Path(p) for p in (args.paths or ["docs"])]
    pastas: set[pathlib.Path] = set()
    for r in raizes:
        if r.name == "sequence" and r.is_dir():          # docs/<projeto>/sequence
            pastas.add(r)
        if (r / "sequence").is_dir():                     # docs/<projeto>
            pastas.add(r / "sequence")
        pastas.update(s for s in r.glob("*/sequence") if s.is_dir())   # docs/
    pastas = sorted(pastas)
    if not pastas:
        print(f"nenhuma pasta */sequence em {' '.join(map(str, raizes))}", file=sys.stderr)
        return 1

    falhas = 0
    total = 0
    for pasta in pastas:
        # Dois layouts (decisão D1): plano em <sequence>/specs/ até ~80 specs, por módulo em
        # <sequence>/<modulo>/specs/ acima disso. A unidade de pareamento é uma pasta `specs`
        # e o diretório que a contém — assim os dois funcionam sem caso especial.
        grupos = sorted({d.parent for d in pasta.rglob("specs") if d.is_dir()}) or [pasta]
        for base in grupos:
            print(f"\n### {base}")
            mds = sorted(p for p in base.glob("*.md") if p.name not in NAO_SAO_FLUXO)
            specs = sorted((base / "specs").glob("*.spec.json"))

            # pareamento nos dois sentidos
            nomes_md = {p.stem for p in mds}
            nomes_spec = {p.name.removesuffix(".spec.json") for p in specs}
            for orfao in sorted(nomes_spec - nomes_md):
                print(f"[ERRO] {base}: spec sem documentação — falta {orfao}.md")
                falhas += 1
            for orfao in sorted(nomes_md - nomes_spec):
                print(f"[ERRO] {base}: documentação sem spec — {orfao}.md não tem specs/{orfao}.spec.json")
                falhas += 1

            for md in mds:
                spec_path = base / "specs" / f"{md.stem}.spec.json"
                if not spec_path.exists():
                    continue  # já reportado como órfão
                total += 1
                rep = conferir_fluxo(md, spec_path, render, args.fix)
                print(rep.render())
                if rep.erros:
                    falhas += 1

    print(f"\n{total} documento(s) conferido(s), {falhas} com falha.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
