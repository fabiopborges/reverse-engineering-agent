#!/usr/bin/env python3
"""Funde os fragmentos de achados produzidos em paralelo num único findings.json.

Com um `security-analyst` por módulo, cada um grava seu próprio fragmento em
`security/parts/<nome>.json` — um arquivo por analista, para que ninguém sobrescreva
ninguém. Este script junta os fragmentos de forma determinística.

Fundir à mão é onde nascem contadores que não batem: achado repetido em dois fragmentos,
`analyzedAt` de uma rodada com `commit` de outra, módulo avaliado que some da lista.
Aqui cada uma dessas situações é erro nomeado, não surpresa no relatório.

Regras:
    findings, recommendations             concatenados; id repetido é ERRO
    controls                              id repetido funde se idêntico; divergente é ERRO
    project, target, supplyChain          primeiro fragmento não vazio; divergência é ERRO
    provenance.method/filesExamined/...   união, mantendo a ordem de aparição
    provenance.analyzedAt                 o mais recente
    provenance.commit / catalogVersion    precisam coincidir entre os fragmentos

Uso:
    python3 merge_findings.py docs/<slug>/security/parts/ -o docs/<slug>/security/findings.json
    python3 merge_findings.py a.json b.json --dry-run
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

# Achado e recomendação são trabalho de um analista: id repetido é colisão.
# Controle é observação sobre o MESMO sistema — dois analistas descrevendo "TLS no
# transporte" com o mesmo id é o esperado. Repetição idêntica funde; divergente é erro,
# porque um controle que um chama de quebrado e outro de efetivo não se resolve sozinho.
LISTAS_EXCLUSIVAS = ("findings", "recommendations")
LISTAS_COMPARTILHADAS = ("controls",)
LISTAS_DE_ID = LISTAS_EXCLUSIVAS + LISTAS_COMPARTILHADAS
UNIAO_PROVENANCE = ("method", "filesExamined", "limitations", "notAssessed", "modulesAssessed")
ESCALARES_IGUAIS = ("commit", "catalogVersion")


def ler(caminho: pathlib.Path) -> dict | None:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[ERRO] {caminho}: {exc}", file=sys.stderr)
        return None


def coletar(entradas: list[str]) -> list[tuple[pathlib.Path, dict]]:
    arquivos: list[pathlib.Path] = []
    for bruto in entradas:
        p = pathlib.Path(bruto)
        if p.is_dir():
            arquivos.extend(sorted(a for a in p.glob("*.json")))
        else:
            arquivos.append(p)
    partes = []
    for arq in arquivos:
        doc = ler(arq)
        if doc is not None:
            partes.append((arq, doc))
    return partes


def fundir(partes: list[tuple[pathlib.Path, dict]]) -> tuple[dict, list[str]]:
    erros: list[str] = []
    saida: dict = {"findingsVersion": "1.0"}
    origem_id: dict[str, dict[str, str]] = {c: {} for c in LISTAS_DE_ID}
    compartilhados: dict[str, dict] = {}
    prov: dict = {}
    nao_avaliados: dict[str, dict] = {}

    for arq, doc in partes:
        versao = doc.get("findingsVersion")
        if versao and versao > saida["findingsVersion"]:
            saida["findingsVersion"] = versao

        for chave in ("project", "target", "supplyChain"):
            valor = doc.get(chave)
            if not valor:
                continue
            if chave not in saida:
                saida[chave] = valor
            elif saida[chave] != valor:
                erros.append(f"{arq.name}: '{chave}' diverge do fragmento anterior — "
                             "os fragmentos precisam descrever o mesmo alvo")

        for chave in LISTAS_DE_ID:
            for item in doc.get(chave) or []:
                ident = item.get("id")
                visto = origem_id[chave].get(ident) if ident else None
                if visto and chave in LISTAS_COMPARTILHADAS:
                    anterior = compartilhados.get(f"{chave}/{ident}")
                    if anterior != item:
                        erros.append(f"{arq.name}: '{chave}' {ident!r} descrito de forma diferente "
                                     f"em {visto} — analistas divergem sobre o mesmo controle; "
                                     "resolva antes de fundir")
                    continue
                if visto:
                    origem = ("dentro do fragmento" if visto == arq.name
                              else f"já veio de {visto} — dois analistas usaram o mesmo id")
                    erros.append(f"{arq.name}: id {ident!r} em '{chave}' {origem}")
                    continue
                if ident:
                    origem_id[chave][ident] = arq.name
                    if chave in LISTAS_COMPARTILHADAS:
                        compartilhados[f"{chave}/{ident}"] = item
                saida.setdefault(chave, []).append(item)

        p = doc.get("provenance") or {}
        for chave in UNIAO_PROVENANCE:
            for valor in p.get(chave) or []:
                if valor not in prov.setdefault(chave, []):
                    prov[chave].append(valor)
        for n in p.get("modulesNotAssessed") or []:
            if n.get("id") and n["id"] not in nao_avaliados:
                nao_avaliados[n["id"]] = n
        for chave in ESCALARES_IGUAIS:
            if not p.get(chave):
                continue
            if chave not in prov:
                prov[chave] = p[chave]
            elif prov[chave] != p[chave]:
                erros.append(f"{arq.name}: provenance.{chave} = {p[chave]!r} diverge de "
                             f"{prov[chave]!r} — fragmentos de rodadas diferentes não se fundem")
        if p.get("analyzedAt"):
            prov["analyzedAt"] = max(prov.get("analyzedAt", ""), p["analyzedAt"])

    if nao_avaliados:
        prov["modulesNotAssessed"] = [nao_avaliados[k] for k in sorted(nao_avaliados)]
    # Módulo que apareceu como avaliado e como não avaliado é contradição, não detalhe.
    for mid in set(prov.get("modulesAssessed", [])) & set(nao_avaliados):
        erros.append(f"módulo {mid!r} aparece como avaliado E como não avaliado")
    if prov:
        saida["provenance"] = prov
    return saida, erros


def main() -> int:
    ap = argparse.ArgumentParser(description="Funde fragmentos de achados em um findings.json.")
    ap.add_argument("partes", nargs="+", help="arquivos .json ou a pasta parts/")
    ap.add_argument("-o", "--saida", help="arquivo de saída (padrão: stdout)")
    ap.add_argument("--dry-run", action="store_true", help="não grava; só relata")
    ap.add_argument("--catalogo", help="catálogo ASVS alternativo")
    args = ap.parse_args()

    partes = coletar(args.partes)
    if not partes:
        print("nenhum fragmento legível", file=sys.stderr)
        return 1

    doc, erros = fundir(partes)
    if erros:
        for e in erros:
            print(f"[ERRO] {e}", file=sys.stderr)
        print(f"\n{len(erros)} problema(s) na fusão — nada gravado.", file=sys.stderr)
        return 1

    # Fragmento válido isoladamente não garante conjunto válido: o que falta só aparece
    # depois de juntar (recomendação mínima, alvo, cobertura por módulo).
    from asvs_rules import Catalogo
    from security_report import mapa_de_modulos, validar
    referencia = pathlib.Path(args.saida) if args.saida else partes[0][0]
    problemas = validar(doc, Catalogo(args.catalogo), mapa_de_modulos(referencia))
    if problemas:
        for p in problemas:
            print(f"[ERRO] fundido: {p}", file=sys.stderr)
        print(f"\n{len(problemas)} problema(s) no documento fundido — nada gravado.", file=sys.stderr)
        return 1

    texto = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    if args.saida and not args.dry_run:
        pathlib.Path(args.saida).write_text(texto, encoding="utf-8")
        print(f"[gravado] {args.saida}")
    elif not args.saida:
        print(texto)
    print(f"{len(partes)} fragmento(s) · {len(doc.get('findings', []))} achado(s) · "
          f"{len(doc.get('recommendations', []))} recomendação(ões) · "
          f"{len(doc.get('controls', []))} controle(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
