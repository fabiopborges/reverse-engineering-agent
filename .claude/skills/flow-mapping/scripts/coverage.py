#!/usr/bin/env python3
"""Gera a cobertura por módulo e o mapa de dependências — no ANALISE.md, por script.

Responde a pergunta que a análise anterior não conseguia responder com número:
**8 fluxos de quantos?** Sem o denominador por módulo, um índice que lista só o que foi
feito lê como cobertura completa.

Escreve apenas entre marcadores, preservando o texto escrito à mão:

    <!-- BEGIN:auto-coverage -->
    ...tabela + diagrama gerados...
    <!-- END:auto-coverage -->

Fontes, nesta ordem de confiança:
    specs em disco      o que foi REALMENTE rastreado (arquivo existe e aponta para o módulo)
    analysis-state.json quantas jornadas foram identificadas e quantas ficaram fora, com motivo
    modules.json        o denominador: quais módulos existem

Uso:
    python3 coverage.py docs/<slug>/          # regrava o bloco no ANALISE.md
    python3 coverage.py docs/                 # todos os projetos
    python3 coverage.py --check docs/         # não escreve; falha se estiver defasado
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

BEGIN, END = "<!-- BEGIN:auto-coverage -->", "<!-- END:auto-coverage -->"
CRIT = {"critical": "crítica", "high": "alta", "medium": "média", "low": "baixa"}
LIMITE_DIAGRAMA_PLANO = 15


def ler(path: pathlib.Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


# ------------------------------------------------------------------ coleta

def coletar(projeto: pathlib.Path) -> dict:
    mapa = ler(projeto / "modules.json") or {}
    estado = ler(projeto / "analysis-state.json") or {}
    modulos = {m["id"]: m for m in mapa.get("modules", [])}

    rastreados: dict[str, list[dict]] = {}
    sem_modulo: list[dict] = []
    for arq in sorted((projeto / "sequence").rglob("*.spec.json")):
        spec = ler(arq)
        if not spec:
            continue
        mid = (spec.get("module") or {}).get("id")
        registro = {"id": spec.get("id", arq.stem), "title": spec.get("title", ""),
                    "crosses": spec.get("crossesModules") or []}
        (rastreados.setdefault(mid, []) if mid else sem_modulo).append(registro)

    por_modulo = {m.get("id"): m for m in estado.get("modules", [])}
    motivos: dict[str, int] = {}
    for j in estado.get("journeys", []):
        if j.get("status") == "skipped" and j.get("skipReason"):
            chave = j["skipReason"].split(" (")[0]
            motivos[chave] = motivos.get(chave, 0) + 1

    return {"mapa": mapa, "estado": estado, "modulos": modulos, "rastreados": rastreados,
            "sem_modulo": sem_modulo, "estado_modulos": por_modulo, "motivos": motivos}


# ---------------------------------------------------------------- diagrama

def _no(mid: str) -> str:
    return "m_" + mid.replace("-", "_")


def camadas(modulos: dict[str, dict]) -> tuple[dict[str, int], list[list[str]]]:
    """Profundidade = maior cadeia de dependências a partir do módulo. Também devolve ciclos."""
    profundidade: dict[str, int] = {}
    ciclos: list[list[str]] = []

    def visitar(mid: str, caminho: list[str]) -> int:
        if mid in caminho:
            ciclo = caminho[caminho.index(mid):] + [mid]
            if ciclo not in ciclos:
                ciclos.append(ciclo)
            return 0
        if mid in profundidade:
            return profundidade[mid]
        deps = [d for d in (modulos.get(mid, {}).get("dependsOn") or []) if d in modulos]
        valor = 1 + max((visitar(d, caminho + [mid]) for d in deps), default=-1)
        profundidade[mid] = valor
        return valor

    for mid in modulos:
        visitar(mid, [])
    return profundidade, ciclos


def diagrama(modulos: dict[str, dict], com_fluxo: set[str]) -> tuple[str, list[list[str]]]:
    if not modulos:
        return "", []
    profundidade, ciclos = camadas(modulos)
    arestas = [(mid, d) for mid, m in modulos.items()
               for d in (m.get("dependsOn") or []) if d in modulos]

    out = ["graph LR"]
    out.append("    classDef semfluxo stroke-dasharray: 5 4,color:#888")

    def declarar(mid: str, pad: str = "    ") -> str:
        rotulo = (modulos[mid].get("name") or mid).replace('"', "'")
        sufixo = ":::semfluxo" if mid not in com_fluxo else ""
        return f'{pad}{_no(mid)}["{rotulo}"]{sufixo}'

    if arestas and len(modulos) > LIMITE_DIAGRAMA_PLANO:
        # Acima de ~15 módulos, um grafo solto é ilegível: agrupa por profundidade de
        # dependência, que é a leitura que interessa (quem está na base, quem está na borda).
        por_camada: dict[int, list[str]] = {}
        for mid in modulos:
            por_camada.setdefault(profundidade.get(mid, 0), []).append(mid)
        for nivel in sorted(por_camada):
            out.append(f'    subgraph camada{nivel}["camada {nivel}"]')
            out.append("        direction TB")
            for mid in sorted(por_camada[nivel]):
                out.append(declarar(mid, "        "))
            out.append("    end")
    else:
        for mid in sorted(modulos):
            out.append(declarar(mid))
    for origem, destino in sorted(arestas):
        out.append(f"    {_no(origem)} --> {_no(destino)}")
    return "\n".join(out), ciclos


# ------------------------------------------------------------------ bloco

def bloco(dados: dict) -> str:
    modulos, rastreados = dados["modulos"], dados["rastreados"]
    estado_modulos, motivos = dados["estado_modulos"], dados["motivos"]
    com_fluxo = {mid for mid in rastreados if mid in modulos}

    linhas = ["## Cobertura por módulo", ""]
    if not modulos:
        boundary = (dados["mapa"].get("detection") or {}).get("boundaryFound")
        if boundary is False:
            linhas += ["O projeto **não tem fronteira de módulo declarada** (monólito organizado "
                       "por camada). A cobertura é declarada por ponto de entrada, não por módulo.",
                       ""]
        else:
            linhas += ["Sem `modules.json`: não há denominador por módulo. Rode `/re-modules`.", ""]
        return "\n".join(linhas).rstrip()

    linhas += ["| Módulo | id | Criticidade | Entradas | Jornadas | Rastreadas | Cobertura |",
               "|---|---|---|---|---|---|---|"]
    total_eps = total_jornadas = total_rastreadas = 0
    for mid in sorted(modulos):
        m = modulos[mid]
        est = estado_modulos.get(mid, {})
        eps = est.get("entrypoints", 0)
        jornadas = est.get("journeys", 0)
        feitas = len(rastreados.get(mid, []))
        total_eps += eps
        total_jornadas += jornadas
        total_rastreadas += feitas
        pct = f"{100 * feitas // jornadas}%" if jornadas else ("—" if not feitas else "s/ backlog")
        linhas.append(f"| {m.get('name', mid)} | `{mid}` | {CRIT.get(m.get('criticality', ''), '—')} "
                      f"| {eps or '—'} | {jornadas or '—'} | {feitas} | {pct} |")
    linhas.append(f"| **Total** | {len(modulos)} módulo(s) | | {total_eps or '—'} | "
                  f"{total_jornadas or '—'} | {total_rastreadas} | "
                  f"**{len(com_fluxo)} de {len(modulos)} módulos com ao menos um fluxo** |")
    linhas.append("")

    vazios = sorted(set(modulos) - com_fluxo)
    if vazios:
        linhas += [f"**{len(vazios)} módulo(s) sem nenhum fluxo rastreado:** "
                   + ", ".join(f"`{v}`" for v in vazios) + ".",
                   "", "Não é ausência de importância — é o que esta rodada não cobriu, dito em "
                   "número para não ser confundido com cobertura completa.", ""]
    if dados["sem_modulo"]:
        linhas += [f"**{len(dados['sem_modulo'])} fluxo(s) sem módulo declarado:** "
                   + ", ".join(f"`{s['id']}`" for s in dados["sem_modulo"])
                   + " — não contam para a cobertura de módulo nenhum.", ""]
    if motivos:
        linhas += ["### Jornadas fora do plano, por motivo", "",
                   "| Motivo | Jornadas |", "|---|---|"]
        linhas += [f"| {motivo} | {n} |" for motivo, n in sorted(motivos.items(), key=lambda kv: -kv[1])]
        linhas.append("")

    graf, ciclos = diagrama(modulos, com_fluxo)
    if graf and "-->" not in graf:
        # Doze caixas soltas não são um mapa. Dizer por que não há aresta informa mais.
        linhas += ["### Mapa de dependências entre módulos", "",
                   "Nenhuma dependência declarada entre os módulos. O `dependsOn` só é extraído "
                   "de manifesto que a declare (`ProjectReference` no .NET, dependência interna "
                   "em workspace Node); em Django, Python ou Go ele fica vazio até que alguém "
                   "confirme as dependências reais — é trabalho do `module-scout`, com evidência.",
                   ""]
    elif graf:
        linhas += ["### Mapa de dependências entre módulos", "",
                   "Gerado a partir de `dependsOn` no `modules.json` — o que o manifesto declara, "
                   "não o que o código insinua. Traço pontilhado: módulo sem nenhum fluxo rastreado.",
                   "", "```mermaid", graf, "```", ""]
    if ciclos:
        linhas += ["**Ciclo(s) de dependência entre módulos:**", ""]
        linhas += [f"- `{' → '.join(c)}`" for c in ciclos]
        linhas += ["", "Um ciclo entre módulos costuma indicar fronteira no lugar errado — vale "
                   "confirmar antes de tratar como fato do desenho.", ""]
    return "\n".join(linhas).rstrip()


# ------------------------------------------------------------------ escrita

def escrever(alvo: pathlib.Path, corpo: str, check: bool) -> bool:
    novo_bloco = f"{BEGIN}\n{corpo}\n{END}"
    if alvo.exists():
        atual = alvo.read_text(encoding="utf-8")
        if BEGIN in atual and END in atual:
            cabeca, resto = atual.split(BEGIN, 1)
            _, cauda = resto.split(END, 1)
            novo = cabeca + novo_bloco + cauda
        else:
            novo = atual.rstrip() + "\n\n" + novo_bloco + "\n"
        mudou = novo != atual
    else:
        novo = f"# Log de análise\n\n{novo_bloco}\n"
        mudou = True
    if mudou and not check:
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(novo, encoding="utf-8")
    return mudou


def projetos_em(raizes: list[str]) -> list[pathlib.Path]:
    achados: list[pathlib.Path] = []
    for bruto in raizes:
        p = pathlib.Path(bruto)
        if (p / "sequence").is_dir():
            achados.append(p)
        achados.extend(sorted(d for d in p.glob("*") if (d / "sequence").is_dir()))
    return sorted(set(achados))


def main() -> int:
    ap = argparse.ArgumentParser(description="Gera a cobertura por módulo no ANALISE.md.")
    ap.add_argument("paths", nargs="*", default=["docs"])
    ap.add_argument("--check", action="store_true", help="apenas verifica se está atualizado")
    args = ap.parse_args()

    projetos = projetos_em(args.paths or ["docs"])
    if not projetos:
        print(f"nenhum projeto com sequence/ em {' '.join(args.paths or ['docs'])}", file=sys.stderr)
        return 1

    defasados = []
    for projeto in projetos:
        alvo = projeto / "sequence" / "ANALISE.md"
        if escrever(alvo, bloco(coletar(projeto)), args.check):
            defasados.append(alvo)
        else:
            print(f"[OK] {alvo}")
    print(f"{len(projetos)} projeto(s).")
    for d in defasados:
        print(f"[{'DEFASADO' if args.check else 'atualizado'}] {d}")
    return 1 if (args.check and defasados) else 0


if __name__ == "__main__":
    sys.exit(main())
