#!/usr/bin/env python3
"""Inventário de dependências e cruzamento com vulnerabilidades conhecidas.

Lê os manifestos do alvo, extrai as dependências com a versão que de fato será
instalada, e cruza com a base local. Três princípios que mudam o resultado:

  1. **Versão não fixada não é versão segura.** `Django>=4.2,<5.0` não permite
     dizer nada sobre CVE: a resolução depende do momento da instalação. Essas
     entram como NÃO AVALIÁVEL e viram achado próprio (ASVS V15.2.1), em vez de
     serem silenciosamente contadas como limpas.

  2. **Ausência de alerta não é ausência de risco.** A base embutida é semente,
     não feed. O relatório sempre imprime a data dela e quantas dependências
     ficaram sem avaliação.

  3. **Consulta externa é opt-in.** `--online` envia os NOMES das dependências
     do alvo para um terceiro (OSV.dev). Isso é exfiltração de metadado do
     projeto analisado e exige decisão de quem opera, nunca padrão.

Uso:
    python3 supply_chain.py /caminho/do/alvo
    python3 supply_chain.py /caminho/do/alvo --json saida.json
    python3 supply_chain.py /caminho/do/alvo --online     # consulta OSV.dev
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

AQUI = pathlib.Path(__file__).resolve().parent
BASE_PADRAO = AQUI.parent / "data" / "cve-seed.json"

IGNORAR = {"node_modules", ".venv", "venv", "vendor", "target", "dist", "build",
           ".git", "__pycache__", "site-packages", ".tox"}


# ------------------------------------------------------------------ versões

def parse_versao(v: str) -> tuple | None:
    """'1.2.3-rc1' -> (1,2,3). Devolve None quando não dá para comparar."""
    m = re.match(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?", (v or "").strip())
    if not m:
        return None
    return tuple(int(g) if g else 0 for g in m.groups())


def afetada(versao: str, faixa: str) -> bool | None:
    """A versão cai na faixa afetada? None = não avaliável."""
    atual = parse_versao(versao)
    if atual is None:
        return None
    m = re.match(r"^\s*(<=|>=|<|>|==)?\s*(.+)$", faixa.strip())
    if not m:
        return None
    op, alvo_txt = m.group(1) or "<", m.group(2)
    alvo = parse_versao(alvo_txt)
    if alvo is None:
        return None
    return {"<": atual < alvo, "<=": atual <= alvo, ">": atual > alvo,
            ">=": atual >= alvo, "==": atual == alvo}[op]


PIN_EXATO = re.compile(r"^\s*(==|=)\s*[\d]")


def fixada(spec: str) -> str | None:
    """Devolve a versão quando o spec fixa uma só; None quando é faixa."""
    s = (spec or "").strip()
    if not s:
        return None
    if PIN_EXATO.match(s):
        return s.lstrip("= ").strip()
    if re.match(r"^\d", s):          # '4.2.1' puro (package-lock, go.mod, Cargo.lock)
        return s
    return None                       # >=, ^, ~, faixas, ranges


# ------------------------------------------------------------------ manifestos

def ler_requirements(p: pathlib.Path) -> list[dict]:
    deps = []
    for linha in p.read_text(encoding="utf-8", errors="replace").splitlines():
        linha = linha.split("#")[0].strip()
        if not linha or linha.startswith("-"):
            continue
        m = re.match(r"^([A-Za-z0-9._-]+)\s*(\[.*?\])?\s*(.*)$", linha)
        if m:
            deps.append({"package": m.group(1).lower(), "spec": m.group(3).strip(),
                         "ecosystem": "PyPI", "manifest": str(p)})
    return deps


def ler_package_json(p: pathlib.Path) -> list[dict]:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    deps = []
    for secao in ("dependencies", "devDependencies"):
        for nome, spec in (d.get(secao) or {}).items():
            deps.append({"package": nome.lower(), "spec": str(spec),
                         "ecosystem": "npm", "manifest": str(p)})
    return deps


def ler_package_lock(p: pathlib.Path) -> list[dict]:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    deps = []
    for caminho, info in (d.get("packages") or {}).items():
        if not caminho or not isinstance(info, dict) or not info.get("version"):
            continue
        nome = caminho.split("node_modules/")[-1]
        deps.append({"package": nome.lower(), "spec": info["version"],
                     "ecosystem": "npm", "manifest": str(p)})
    for nome, info in (d.get("dependencies") or {}).items():   # lockfile v1
        if isinstance(info, dict) and info.get("version"):
            deps.append({"package": nome.lower(), "spec": info["version"],
                         "ecosystem": "npm", "manifest": str(p)})
    return deps


def ler_go_mod(p: pathlib.Path) -> list[dict]:
    deps, dentro = [], False
    for linha in p.read_text(encoding="utf-8", errors="replace").splitlines():
        t = linha.strip()
        if t.startswith("require ("):
            dentro = True; continue
        if dentro and t == ")":
            dentro = False; continue
        alvo = t[len("require "):] if t.startswith("require ") else (t if dentro else "")
        m = re.match(r"^([^\s]+)\s+v([\d][^\s]*)", alvo)
        if m:
            deps.append({"package": m.group(1), "spec": m.group(2),
                         "ecosystem": "Go", "manifest": str(p)})
    return deps


def ler_cargo_lock(p: pathlib.Path) -> list[dict]:
    deps, nome = [], None
    for linha in p.read_text(encoding="utf-8", errors="replace").splitlines():
        t = linha.strip()
        if t == "[[package]]":
            nome = None
        elif t.startswith("name ="):
            nome = t.split("=", 1)[1].strip().strip('"')
        elif t.startswith("version =") and nome:
            deps.append({"package": nome.lower(), "spec": t.split("=", 1)[1].strip().strip('"'),
                         "ecosystem": "crates.io", "manifest": str(p)})
            nome = None
    return deps


def ler_pom(p: pathlib.Path) -> list[dict]:
    texto = p.read_text(encoding="utf-8", errors="replace")
    deps = []
    for bloco in re.findall(r"<dependency>(.*?)</dependency>", texto, re.S):
        g = re.search(r"<groupId>(.*?)</groupId>", bloco)
        a = re.search(r"<artifactId>(.*?)</artifactId>", bloco)
        v = re.search(r"<version>(.*?)</version>", bloco)
        if g and a:
            deps.append({"package": f"{g.group(1).strip()}:{a.group(1).strip()}",
                         "spec": (v.group(1).strip() if v else ""),
                         "ecosystem": "Maven", "manifest": str(p)})
    return deps


def ler_composer(p: pathlib.Path) -> list[dict]:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    deps = []
    for secao in ("require", "require-dev"):
        for nome, spec in (d.get(secao) or {}).items():
            if "/" in nome:
                deps.append({"package": nome.lower(), "spec": str(spec),
                             "ecosystem": "Packagist", "manifest": str(p)})
    return deps


LEITORES = {
    "requirements.txt": ler_requirements, "requirements-dev.txt": ler_requirements,
    "package-lock.json": ler_package_lock, "package.json": ler_package_json,
    "go.mod": ler_go_mod, "Cargo.lock": ler_cargo_lock,
    "pom.xml": ler_pom, "composer.json": ler_composer,
}


def coletar(raiz: pathlib.Path) -> tuple[list[dict], list[str]]:
    deps, manifestos = [], []
    for p in sorted(raiz.rglob("*")):
        if not p.is_file() or any(parte in IGNORAR for parte in p.parts):
            continue
        leitor = LEITORES.get(p.name)
        if leitor is None and p.suffix == ".txt" and (
            p.name.startswith("requirements") or p.parent.name in ("requirements", "requirements.d")
        ):
            leitor = ler_requirements
        if leitor:
            try:
                achadas = leitor(p)
            except OSError:
                continue
            if achadas:
                deps.extend(achadas)
                manifestos.append(str(p.relative_to(raiz)))
    # Um pacote aparece uma vez só. Quando o lockfile e o manifesto discordam, o
    # lockfile vence: ele diz a versão que será instalada, o manifesto diz a que
    # se aceita. Avaliar CVE contra a intenção, e não contra o instalado, dá
    # falso negativo.
    vistos, unicas = {}, []
    for d in sorted(deps, key=lambda x: 0 if "lock" in pathlib.Path(x["manifest"]).name.lower() else 1):
        chave = (d["ecosystem"], d["package"])
        if chave not in vistos:
            vistos[chave] = d
            unicas.append(d)
    return unicas, manifestos


# ------------------------------------------------------------------ cruzamento

def cruzar(deps: list[dict], base: dict) -> tuple[list[dict], list[dict]]:
    avisos, nao_avaliaveis = [], []
    por_chave: dict[tuple, list] = {}
    for a in base.get("advisories", []):
        por_chave.setdefault((a["ecosystem"], a["package"].lower()), []).append(a)

    for d in deps:
        versao = fixada(d["spec"])
        if versao is None:
            nao_avaliaveis.append(d)
            continue
        for a in por_chave.get((d["ecosystem"], d["package"]), []):
            veredito = afetada(versao, a["affected"])
            if veredito is None:
                nao_avaliaveis.append(d)
            elif veredito:
                avisos.append({"package": d["package"], "version": versao,
                               "ecosystem": d["ecosystem"], "id": a["id"],
                               "severity": a["severity"], "summary": a["summary"],
                               "fixedIn": a.get("fixedIn", ""), "manifest": d["manifest"]})
    return avisos, nao_avaliaveis


def consultar_osv(deps: list[dict]) -> list[dict]:
    """Consulta OSV.dev. Enviar nome de dependência do alvo a terceiro é decisão do operador."""
    import urllib.request
    ECO = {"PyPI": "PyPI", "npm": "npm", "Go": "Go", "crates.io": "crates.io",
           "Maven": "Maven", "Packagist": "Packagist"}
    achados = []
    for d in deps:
        versao = fixada(d["spec"])
        if versao is None:
            continue
        corpo = json.dumps({"version": versao,
                            "package": {"name": d["package"], "ecosystem": ECO.get(d["ecosystem"], d["ecosystem"])}}).encode()
        req = urllib.request.Request("https://api.osv.dev/v1/query", data=corpo,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                dados = json.loads(r.read())
        except Exception as exc:                      # noqa: BLE001 — rede é melhor degradar que abortar
            print(f"  aviso: consulta a {d['package']} falhou ({exc})", file=sys.stderr)
            continue
        for v in dados.get("vulns", []):
            sev = "unknown"
            for s in v.get("severity", []):
                sev = s.get("score", "unknown")
            achados.append({"package": d["package"], "version": versao, "ecosystem": d["ecosystem"],
                            "id": v.get("id", "?"), "severity": sev if sev in ("critical", "high", "medium", "low") else "unknown",
                            "summary": (v.get("summary") or v.get("details", ""))[:200],
                            "fixedIn": "", "manifest": d["manifest"]})
    return achados


def main() -> int:
    ap = argparse.ArgumentParser(description="Inventário de dependências e cruzamento com vulnerabilidades.")
    ap.add_argument("raiz", help="raiz do projeto analisado")
    ap.add_argument("--base", help="base de vulnerabilidades alternativa")
    ap.add_argument("--json", help="grava o resultado em JSON (bloco supplyChain dos achados)")
    ap.add_argument("--online", action="store_true",
                    help="consulta OSV.dev — ENVIA os nomes das dependências do alvo para um terceiro")
    args = ap.parse_args()

    raiz = pathlib.Path(args.raiz)
    if not raiz.is_dir():
        print(f"ERRO: {raiz} não é um diretório", file=sys.stderr)
        return 1

    base = json.loads(pathlib.Path(args.base or BASE_PADRAO).read_text(encoding="utf-8"))
    deps, manifestos = coletar(raiz)
    avisos, nao_avaliaveis = cruzar(deps, base)

    origem = f"semente local de {base['_meta']['atualizadoEm']}"
    if args.online:
        print("ATENÇÃO: --online envia os nomes das dependências deste projeto para api.osv.dev.\n", file=sys.stderr)
        onlines = consultar_osv(deps)
        ids = {a["id"] for a in avisos}
        avisos.extend(a for a in onlines if a["id"] not in ids)
        origem += " + OSV.dev (consulta ao vivo)"

    print(f"manifestos: {len(manifestos)} · dependências: {len(deps)}")
    for m in manifestos:
        print(f"  {m}")
    print(f"\nbase: {origem}")

    if avisos:
        ordem = {"critical": 0, "high": 1, "medium": 2, "low": 3, "unknown": 4}
        print(f"\n{len(avisos)} aviso(s):")
        for a in sorted(avisos, key=lambda x: ordem.get(x["severity"], 9)):
            corrige = f" · corrigido em {a['fixedIn']}" if a["fixedIn"] else ""
            print(f"  [{a['severity'].upper():<8}] {a['package']} {a['version']} — {a['id']}{corrige}")
            print(f"             {a['summary']}")
    else:
        print("\nnenhum aviso conhecido para as dependências com versão fixada.")

    if nao_avaliaveis:
        pacotes = sorted({d["package"] for d in nao_avaliaveis})
        print(f"\n{len(pacotes)} dependência(s) NÃO AVALIÁVEL(is) — versão não fixada no manifesto:")
        print("  " + ", ".join(pacotes[:20]) + (" …" if len(pacotes) > 20 else ""))
        print("  Faixa de versão não permite afirmar nada sobre vulnerabilidade conhecida.")
        print("  Isto é, por si só, um achado: ASVS V15.2.1 (dependência inventariada e verificada).")

    print("\nAusência de aviso não é ausência de risco: a base local é semente, não feed.")

    if args.json:
        # Dentro de supplyChain, e não num campo com underscore ao lado: o schema de achados
        # recusa propriedade não declarada, então a saída deste script precisava ser editada à
        # mão antes de virar fragmento — e o que se edita à mão é o que se perde.
        saida = {"supplyChain": {
            "manifests": manifestos, "dependencies": len(deps), "database": origem,
            "advisories": avisos,
            "notAssessable": sorted({d["package"] for d in nao_avaliaveis}),
        }}
        pathlib.Path(args.json).write_text(json.dumps(saida, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nJSON gravado em {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
