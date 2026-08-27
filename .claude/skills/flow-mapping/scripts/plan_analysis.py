#!/usr/bin/env python3
"""Monta o backlog de jornadas a partir do mapa de módulos e dos inventários por módulo.

É o gate de orçamento: mostra a matriz módulo × jornadas — o que entra, o que fica de fora
e por quê — **antes** de gastar contexto rastreando. E grava tudo em `analysis-state.json`,
que é o que permite fechar a sessão e retomar de onde parou.

Divisão de trabalho, como no resto do repositório:

    Python  ordena, aplica cota, corta no teto, conta, escreve o motivo de cada exclusão.
    Agente  classifica a categoria de cada ponto de entrada, funde candidatos em jornada,
            dá título de negócio.

Ordem de prioridade (a mesma da skill flow-mapping, agora executável):
    auth > domain-write > integration > read > job > util,
    e, dentro da categoria, critical > high > medium > low.

Uso:
    python3 plan_analysis.py docs/<slug>/                      # planeja e grava o estado
    python3 plan_analysis.py docs/<slug>/ --cota 6 --teto 60
    python3 plan_analysis.py docs/<slug>/ --dry-run            # só mostra, não grava
    python3 plan_analysis.py --validar docs/<slug>/analysis-state.json
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
import pathlib
import re
import sys
import time

VERSAO = "1.0"
AQUI = pathlib.Path(__file__).resolve().parent
SCHEMA = AQUI.parent / "schema" / "analysis-state.schema.json"
SCHEMA_EP = AQUI.parent / "schema" / "entrypoints.schema.json"
REPO_ROOT = AQUI.parents[4]

COTA_PADRAO = 4
TETO_PADRAO = 40
TOKENS_PADRAO = 40_000            # ver simulacao-csharp-56-modulos.md; banda 30–60k

CAT_ORDEM = {"auth": 0, "domain-write": 1, "integration": 2, "read": 3, "job": 4, "util": 5}
CRIT_ORDEM = {"critical": 0, "high": 1, "medium": 2, "low": 3}
CRIT_PT = {"critical": "crítica", "high": "alta", "medium": "média", "low": "baixa"}

# Status que representam trabalho já feito ou em curso: nunca são rebaixados por um
# replanejamento. Reduzir cota não pode apagar rastreamento que já custou contexto.
INTOCAVEIS = {"traced", "tracing", "failed"}
PRESERVAR = ("title", "notes", "crossesModules", "mergedFrom", "spec", "costTokens")


def importar_jsonschema():
    try:
        import jsonschema
        return jsonschema
    except ImportError:
        for sp in sorted((REPO_ROOT / ".venv" / "lib").glob("python*/site-packages")):
            sys.path.insert(0, str(sp))
        try:
            import jsonschema
            return jsonschema
        except ImportError:
            print("ERRO: dependência 'jsonschema' ausente "
                  f"(pip install -r {REPO_ROOT / 'requirements.txt'})", file=sys.stderr)
            raise SystemExit(1)


def ler_json(path: pathlib.Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[ERRO] {path}: {exc}", file=sys.stderr)
        return None


# ------------------------------------------------------------------- categoria

VERBO_ESCRITA = re.compile(r"^\s*(POST|PUT|PATCH|DELETE)\b", re.I)
VERBO_LEITURA = re.compile(r"^\s*(GET|HEAD|OPTIONS)\b", re.I)


def derivar_categoria(ep: dict) -> str:
    """Fallback declarado: quando ninguém classificou, deriva do tipo e do verbo.

    É palpite estrutural, não julgamento — por isso a jornada resultante fica marcada
    com `categoryDerived: true` e o relatório informa quantas estão nessa condição.
    """
    kind = ep.get("kind", "unknown")
    ref = ep.get("reference", "")
    if kind in ("scheduled-job", "queue-consumer", "event-handler", "lifecycle-hook"):
        return "job"
    if kind in ("cli", "library-api", "binary-export"):
        return "util"
    if kind == "webhook":
        return "integration"
    if VERBO_ESCRITA.search(ref):
        return "domain-write"
    if VERBO_LEITURA.search(ref):
        return "read"
    return "domain-write" if kind in ("http", "graphql", "grpc") else "util"


def kebab(texto: str) -> str:
    t = re.sub(r"[^A-Za-z0-9]+", "-", texto).strip("-").lower()
    return re.sub(r"-{2,}", "-", t) or "jornada"


# --------------------------------------------------------------------- leitura

def carregar(docs_projeto: pathlib.Path) -> tuple[dict | None, list[dict], list[str]]:
    problemas: list[str] = []
    mapa = None
    caminho_mapa = docs_projeto / "modules.json"
    if caminho_mapa.is_file():
        mapa = ler_json(caminho_mapa)

    inventarios: list[dict] = []
    pasta = docs_projeto / "entrypoints"
    arquivos = sorted(pasta.glob("*.json")) if pasta.is_dir() else []
    if not arquivos:
        um_so = docs_projeto / "entrypoints.json"
        if um_so.is_file():
            arquivos = [um_so]
    for arq in arquivos:
        doc = ler_json(arq)
        if doc is None:
            problemas.append(f"{arq}: ilegível")
            continue
        doc["_file"] = str(arq)
        # O módulo vem do campo `module` do próprio arquivo, nunca do nome do arquivo:
        # inventário SEM módulo é um caso real e frequente (rota declarada no urls.py do
        # projeto, fora de qualquer app). Inferir do nome esconderia esse caso.
        doc.setdefault("module", None)
        inventarios.append(doc)
    return mapa, inventarios, problemas


# ------------------------------------------------------------------ planejamento

def montar_candidatos(inventarios: list[dict], mapa: dict | None) -> list[dict]:
    """Uma jornada candidata por ponto de entrada.

    Fundir candidatos em uma jornada só (rota + task que ela dispara + consumer que a
    recebe são UMA jornada) é julgamento do agente: ele reescreve o item com
    `mergedFrom` e este planejador preserva a fusão nas rodadas seguintes.
    """
    crit_modulo = {m["id"]: m.get("criticality") for m in (mapa or {}).get("modules", [])}
    candidatos: list[dict] = []
    for inv in inventarios:
        modulo = inv.get("module")
        for ep in inv.get("entrypoints", []):
            cat = ep.get("category")
            derivada = cat is None
            cat = cat or derivar_categoria(ep)
            crit = ep.get("criticality") or crit_modulo.get(modulo) or "medium"
            ident = kebab(f"{modulo}-{ep['id']}") if modulo else kebab(ep["id"])
            item = {
                "id": ident,
                "entrypoints": [f"{modulo}/{ep['id']}" if modulo else ep["id"]],
                "title": ep.get("reference", ep["id"]),
                "category": cat,
                "criticality": crit,
                "status": "pending",
                "skipReason": None,
            }
            if derivada:
                item["categoryDerived"] = True
            if modulo:
                item["module"] = modulo
            candidatos.append(item)
    return candidatos


def fundir_com_estado(candidatos: list[dict], anterior: dict | None) -> list[dict]:
    """Replanejar não pode apagar trabalho: status e artefatos já produzidos vencem."""
    if not anterior:
        return candidatos
    antigos = {j["id"]: j for j in anterior.get("journeys", [])}
    resultado: list[dict] = []
    vistos: set[str] = set()
    for novo in candidatos:
        velho = antigos.get(novo["id"])
        if velho:
            for campo in PRESERVAR:
                if velho.get(campo) not in (None, [], ""):
                    novo[campo] = velho[campo]
            if velho.get("status") in INTOCAVEIS:
                novo["status"] = velho["status"]
                novo["skipReason"] = None
            vistos.add(novo["id"])
        resultado.append(novo)
    # Jornada que existia e sumiu do inventário: se já foi rastreada, continua no estado.
    for ident, velho in antigos.items():
        if ident in vistos:
            continue
        if velho.get("status") in INTOCAVEIS or velho.get("mergedFrom"):
            velho.setdefault("notes", "")
            velho["notes"] = (velho["notes"] + "; " if velho["notes"] else "") + \
                "ponto de entrada não apareceu no inventário desta rodada"
            resultado.append(velho)
    return resultado


def ordenar_e_cotar(journeys: list[dict], mapa: dict | None, cota: int, teto: int) -> list[dict]:
    crit_modulo = {m["id"]: m.get("criticality", "medium") for m in (mapa or {}).get("modules", [])}

    def chave(j):
        return (CAT_ORDEM.get(j.get("category", "util"), 9),
                CRIT_ORDEM.get(j.get("criticality", "medium"), 9),
                j["id"])

    por_modulo: dict[str, list[dict]] = {}
    for j in journeys:
        por_modulo.setdefault(j.get("module") or "(sem módulo)", []).append(j)

    dentro_da_cota: list[dict] = []
    for modulo, itens in por_modulo.items():
        itens.sort(key=chave)
        for pos, j in enumerate(itens, 1):
            j["rank"] = pos
            if j.get("status") in INTOCAVEIS:
                dentro_da_cota.append(j)
                continue
            if pos <= cota:
                j["status"] = "pending"
                j["skipReason"] = None
                dentro_da_cota.append(j)
            else:
                j["status"] = "skipped"
                j["skipReason"] = (f"fora da cota do módulo (posição {pos} de {len(itens)}, "
                                   f"cota {cota})")

    def chave_global(j):
        return (CRIT_ORDEM.get(crit_modulo.get(j.get("module"), "medium"), 9), *chave(j))

    dentro_da_cota.sort(key=chave_global)
    for pos, j in enumerate(dentro_da_cota, 1):
        if pos > teto and j.get("status") not in INTOCAVEIS:
            j["status"] = "skipped"
            j["skipReason"] = f"fora do teto global (posição {pos} de {len(dentro_da_cota)}, teto {teto})"
    return journeys


def estimar_tokens(journeys: list[dict]) -> tuple[int, str]:
    medidos = [j["costTokens"] for j in journeys if isinstance(j.get("costTokens"), int)]
    if len(medidos) >= 3:
        media = round(sum(medidos) / len(medidos))
        return media, f"medido em {len(medidos)} jornada(s) deste projeto"
    return TOKENS_PADRAO, "padrão (não medido) — banda 30–60k, calibra sozinho após 3 jornadas"


def planejar(docs_projeto: pathlib.Path, cota: int, teto: int) -> tuple[dict, list[str]]:
    mapa, inventarios, problemas = carregar(docs_projeto)
    estado_path = docs_projeto / "analysis-state.json"
    anterior = ler_json(estado_path) if estado_path.is_file() else None

    journeys = ordenar_e_cotar(fundir_com_estado(montar_candidatos(inventarios, mapa), anterior),
                               mapa, cota, teto)

    projeto = (mapa or {}).get("project") or (inventarios[0].get("project") if inventarios else None)
    if not projeto:
        projeto = (anterior or {}).get("project") or {
            "name": docs_projeto.name, "slug": docs_projeto.name, "root": "?"}
    projeto = {k: v for k, v in projeto.items() if k in ("name", "slug", "root", "commit", "languages")}

    eps_por_modulo = {inv.get("module"): len(inv.get("entrypoints", [])) for inv in inventarios}
    modulos_do_mapa = {m["id"]: m for m in (mapa or {}).get("modules", [])}
    ids_modulos = list(modulos_do_mapa) or [m for m in eps_por_modulo if m]

    modulos: list[dict] = []
    for mid in ids_modulos:
        js = [j for j in journeys if j.get("module") == mid]
        planejadas = [j for j in js if j["status"] in ("pending", "tracing")]
        rastreadas = [j for j in js if j["status"] == "traced"]
        puladas = [j for j in js if j["status"] == "skipped"]
        if not js:
            status = "empty"
        elif not planejadas and rastreadas:
            status = "done"
        elif rastreadas:
            status = "in-progress"
        else:
            status = "pending"
        registro = {"id": mid, "status": status, "entrypoints": eps_por_modulo.get(mid, 0),
                    "journeys": len(js), "planned": len(planejadas),
                    "traced": len(rastreadas), "skipped": len(puladas)}
        if mid in modulos_do_mapa:
            registro["name"] = modulos_do_mapa[mid].get("name", mid)
            if modulos_do_mapa[mid].get("criticality"):
                registro["criticality"] = modulos_do_mapa[mid]["criticality"]
        if mid not in eps_por_modulo:
            registro["notes"] = "sem inventário de pontos de entrada nesta rodada"
        modulos.append(registro)

    tokens, base = estimar_tokens(journeys)
    total_eps = sum(eps_por_modulo.values())
    em_jornada = {e for j in journeys if j["status"] != "skipped" for e in j["entrypoints"]}
    doc: dict = {
        "schemaVersion": "1.0",
        "project": projeto,
        "generatedAt": datetime.date.today().isoformat(),
        "budget": {"flowsPerModule": cota, "flowsTotal": teto,
                   "estimatedTokensPerFlow": tokens, "estimateBasis": base},
        "modules": modulos,
        "journeys": journeys,
        "coverage": {
            "modulesTotal": len(ids_modulos),
            "modulesWithJourney": sum(1 for m in modulos if m["journeys"]),
            "modulesWithoutJourney": sum(1 for m in modulos if not m["journeys"]),
            "entrypointsTotal": total_eps,
            "entrypointsPlanned": len(em_jornada),
            "entrypointsSkipped": max(0, total_eps - len(em_jornada)),
            "journeysTraced": sum(1 for j in journeys if j["status"] == "traced"),
        },
    }
    gasto = sum(j["costTokens"] for j in journeys if isinstance(j.get("costTokens"), int))
    if gasto:
        doc["budget"]["spentTokens"] = gasto
    orfas = [j for j in journeys if not j.get("module")]
    if orfas:
        doc["coverage"]["journeysWithoutModule"] = len(orfas)

    perguntas = [q for inv in inventarios for q in inv.get("openQuestions", [])]
    if orfas:
        perguntas.append(
            f"{len(orfas)} jornada(s) partem de código fora de qualquer módulo do mapa: "
            "confira `unassigned` no modules.json e decida se falta um módulo ou se é mesmo "
            "código de projeto (urls.py, settings, script solto).")
    if mapa and mapa.get("detection", {}).get("boundaryFound") is False:
        perguntas.append("Projeto sem fronteira de módulo declarada: as jornadas estão agrupadas "
                         "em '(sem módulo)' e a decomposição por domínio ainda precisa ser feita.")
    if perguntas:
        doc["openQuestions"] = perguntas
    return doc, problemas


# ------------------------------------------------------- atualização por onda

@contextlib.contextmanager
def travado(caminho: pathlib.Path, espera: float | None = None):
    """Trava de arquivo para a marcação do estado.

    O dono do `analysis-state.json` é o orquestrador, e a regra é que só ele marque — mas
    "a regra diz que não acontece" não é controle. Duas marcações simultâneas sem trava
    perdem uma das duas **em silêncio**, e o backlog passa a mentir sobre o que foi feito.
    """
    lock = caminho.with_suffix(".lock")
    espera = float(os.environ.get("RE_LOCK_TIMEOUT", espera if espera is not None else 10.0))
    limite = time.monotonic() + espera
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            if time.monotonic() > limite:
                raise TimeoutError(
                    f"{lock} está travado há mais de {espera:.0f}s. Se nenhum processo estiver "
                    "marcando o estado, apague o arquivo de trava e repita.")
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.unlink()


def marcar(docs_projeto: pathlib.Path, ident: str, status: str, spec: str | None,
           custo: int | None, motivo: str | None) -> int:
    """Atualiza UMA jornada no estado. É como cada onda registra o que terminou.

    Existe como comando para que o agente não edite JSON à mão no meio de uma onda: escrita
    manual de estado é onde nascem contadores que não batem com a realidade. Depois de marcar,
    o plano é recalculado com o mesmo orçamento — status `traced` nunca é rebaixado.
    """
    caminho = docs_projeto / "analysis-state.json"
    try:
        with travado(caminho):
            return _marcar(docs_projeto, caminho, ident, status, spec, custo, motivo)
    except TimeoutError as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        return 1


def _marcar(docs_projeto: pathlib.Path, caminho: pathlib.Path, ident: str, status: str,
            spec: str | None, custo: int | None, motivo: str | None) -> int:
    doc = ler_json(caminho)
    if doc is None:
        print(f"[ERRO] {caminho} não existe — rode o planejamento antes", file=sys.stderr)
        return 1
    alvo = next((j for j in doc.get("journeys", []) if j["id"] == ident), None)
    if alvo is None:
        print(f"[ERRO] jornada {ident!r} não existe no backlog", file=sys.stderr)
        return 1
    if status == "traced" and not (spec or alvo.get("spec")):
        print(f"[ERRO] marcar {ident!r} como 'traced' exige --spec", file=sys.stderr)
        return 1
    if status == "skipped" and not (motivo or alvo.get("skipReason")):
        print(f"[ERRO] marcar {ident!r} como 'skipped' exige --motivo — exclusão sem motivo "
              "lê como cobertura", file=sys.stderr)
        return 1

    alvo["status"] = status
    if spec:
        alvo["spec"] = spec
    if custo is not None:
        alvo["costTokens"] = custo
    alvo["skipReason"] = motivo if status == "skipped" else None
    caminho.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    orc = doc.get("budget", {})
    novo, _ = planejar(docs_projeto, orc.get("flowsPerModule", COTA_PADRAO),
                       orc.get("flowsTotal", TETO_PADRAO))
    caminho.write_text(json.dumps(novo, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    feitas = novo["coverage"]["journeysTraced"]
    pendentes = sum(1 for j in novo["journeys"] if j["status"] == "pending")
    print(f"[{ident}] {status}" + (f" · {spec}" if spec else "") +
          (f" · {custo} tokens" if custo is not None else ""))
    print(f"backlog: {feitas} rastreada(s), {pendentes} pendente(s)")
    return 0


# ------------------------------------------------------------------- validação

def validar(caminho: pathlib.Path) -> int:
    jsonschema = importar_jsonschema()
    doc = ler_json(caminho)
    if doc is None:
        return 1
    erros: list[str] = []
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    for err in sorted(jsonschema.Draft202012Validator(schema).iter_errors(doc),
                      key=lambda e: list(e.path)):
        erros.append(f"schema @ {'/'.join(str(p) for p in err.path) or '(raiz)'}: {err.message}")

    docs_projeto = caminho.parent
    mapa = ler_json(docs_projeto / "modules.json") if (docs_projeto / "modules.json").is_file() else None
    _, inventarios, _ = carregar(docs_projeto)
    ids_modulos = {m["id"] for m in (mapa or {}).get("modules", [])}
    ids_eps = {f"{inv.get('module')}/{ep['id']}" if inv.get("module") else ep["id"]
               for inv in inventarios for ep in inv.get("entrypoints", [])}

    vistos: set[str] = set()
    usados: dict[str, str] = {}
    for j in doc.get("journeys", []):
        if j["id"] in vistos:
            erros.append(f"jornada com id duplicado: {j['id']!r}")
        vistos.add(j["id"])
        if ids_modulos and j.get("module") and j["module"] not in ids_modulos:
            erros.append(f"jornada {j['id']!r} aponta para módulo {j['module']!r}, ausente do modules.json")
        if j["status"] == "skipped" and not j.get("skipReason"):
            erros.append(f"jornada {j['id']!r} está 'skipped' sem motivo — exclusão silenciosa "
                         "lê como cobertura")
        if j["status"] == "traced" and not j.get("spec"):
            erros.append(f"jornada {j['id']!r} está 'traced' sem 'spec'")
        if j["status"] == "traced" and j.get("spec") and not (docs_projeto / j["spec"]).is_file():
            erros.append(f"jornada {j['id']!r}: spec {j['spec']} não existe")
        for ep in j.get("entrypoints", []):
            if ids_eps and ep not in ids_eps:
                erros.append(f"jornada {j['id']!r} cita ponto de entrada {ep!r}, ausente do inventário")
            if j["status"] != "skipped":
                if ep in usados:
                    erros.append(f"ponto de entrada {ep!r} aparece em duas jornadas ativas "
                                 f"({usados[ep]} e {j['id']}) — a jornada pertence ao módulo do seu "
                                 "ponto de entrada; funda as duas ou marque uma como skipped")
                usados[ep] = j["id"]

    for e in erros:
        print(f"[ERRO] {caminho}: {e}")
    if not erros:
        cob = doc.get("coverage", {})
        print(f"[OK] {caminho}: {len(doc.get('journeys', []))} jornada(s), "
              f"{cob.get('modulesTotal', 0)} módulo(s), "
              f"{cob.get('modulesWithoutJourney', 0)} sem jornada")
    return 1 if erros else 0


def validar_inventarios(docs_projeto: pathlib.Path) -> int:
    jsonschema = importar_jsonschema()
    schema = json.loads(SCHEMA_EP.read_text(encoding="utf-8"))
    _, inventarios, problemas = carregar(docs_projeto)
    falhas = len(problemas)
    for p in problemas:
        print(f"[ERRO] {p}")
    for inv in inventarios:
        arq = inv.pop("_file", "?")
        modulo = inv.pop("module", None)
        doc = dict(inv)
        if modulo:
            doc["module"] = modulo
        erros = sorted(jsonschema.Draft202012Validator(schema).iter_errors(doc),
                       key=lambda e: list(e.path))
        ids = [ep["id"] for ep in doc.get("entrypoints", [])]
        dups = sorted({i for i in ids if ids.count(i) > 1})
        for err in erros:
            print(f"[ERRO] {arq}: schema @ {'/'.join(str(p) for p in err.path) or '(raiz)'}: {err.message}")
        for d in dups:
            print(f"[ERRO] {arq}: ponto de entrada com id duplicado: {d!r}")
        if erros or dups:
            falhas += 1
        else:
            print(f"[OK] {arq}: {len(ids)} ponto(s) de entrada")
    return 1 if falhas else 0


# ---------------------------------------------------------------------- saída

def tabela(doc: dict) -> str:
    out = [f"projeto: {doc['project']['name']} ({doc['project']['slug']})",
           f"orçamento: {doc['budget']['flowsPerModule']} jornada(s)/módulo · "
           f"teto {doc['budget']['flowsTotal']}", ""]
    mods = doc.get("modules", [])
    if not mods:
        out.append("nenhum módulo com inventário — rode /re-modules e o entrypoint-scout antes.")
        return "\n".join(out)

    larg = max([len(m["id"]) for m in mods] + [len("módulo")])
    out.append(f"{'módulo'.ljust(larg)}  {'crit':<7} {'entradas':>8} {'jornadas':>8} "
               f"{'plano':>6} {'feito':>6} {'fora':>6}")
    out.append(f"{'-' * larg}  {'-' * 7} {'-' * 8} {'-' * 8} {'-' * 6} {'-' * 6} {'-' * 6}")
    for m in sorted(mods, key=lambda x: (CRIT_ORDEM.get(x.get("criticality", "medium"), 9), x["id"])):
        out.append(f"{m['id'].ljust(larg)}  {CRIT_PT.get(m.get('criticality', ''), '—'):<7} "
                   f"{m.get('entrypoints', 0):>8} {m.get('journeys', 0):>8} "
                   f"{m.get('planned', 0):>6} {m.get('traced', 0):>6} {m.get('skipped', 0):>6}")

    cob = doc.get("coverage", {})
    planejadas = sum(m.get("planned", 0) for m in mods)
    orcamento = planejadas * doc["budget"]["estimatedTokensPerFlow"]
    out += ["", f"{'TOTAL'.ljust(larg)}  {'':<7} {cob.get('entrypointsTotal', 0):>8} "
                f"{len(doc.get('journeys', [])):>8} {planejadas:>6} "
                f"{cob.get('journeysTraced', 0):>6} "
                f"{sum(m.get('skipped', 0) for m in mods):>6}", ""]
    out.append(f"custo estimado do plano: ~{orcamento / 1000:.0f}k tokens "
               f"({planejadas} × {doc['budget']['estimatedTokensPerFlow'] / 1000:.0f}k)")
    out.append(f"base da estimativa: {doc['budget']['estimateBasis']}")

    orfas = [j for j in doc.get("journeys", []) if not j.get("module")]
    if orfas:
        ativas = sum(1 for j in orfas if j["status"] != "skipped")
        out.append(f"\nsem módulo: {len(orfas)} jornada(s) ({ativas} no plano) — código fora de "
                   "qualquer módulo do mapa; ver `unassigned` no modules.json")

    sem = [m["id"] for m in mods if not m.get("journeys")]
    if sem:
        out.append(f"\nmódulos sem jornada nenhuma ({len(sem)}): {', '.join(sem)}")
    derivadas = sum(1 for j in doc.get("journeys", []) if j.get("categoryDerived"))
    if derivadas:
        out.append(f"\n{derivadas} jornada(s) com categoria DERIVADA do verbo/tipo, não classificada "
                   "por quem leu — confira antes de aceitar a ordem.")

    motivos: dict[str, int] = {}
    for j in doc.get("journeys", []):
        if j["status"] == "skipped" and j.get("skipReason"):
            chave = re.sub(r"\(.*?\)", "(...)", j["skipReason"])
            motivos[chave] = motivos.get(chave, 0) + 1
    if motivos:
        out.append("\nfora do plano, por motivo:")
        for motivo, n in sorted(motivos.items(), key=lambda kv: -kv[1]):
            out.append(f"  {n:>4}  {motivo}")
    if doc.get("openQuestions"):
        out.append("\nem aberto:")
        for q in doc["openQuestions"][:10]:
            out.append(f"  - {q}")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Planeja o backlog de jornadas por módulo.")
    ap.add_argument("docs", nargs="?", help="pasta do projeto em docs/ (ex.: docs/meu-projeto)")
    ap.add_argument("--cota", type=int, default=COTA_PADRAO, help=f"jornadas por módulo (padrão: {COTA_PADRAO})")
    ap.add_argument("--teto", type=int, default=TETO_PADRAO, help=f"teto global (padrão: {TETO_PADRAO})")
    ap.add_argument("--dry-run", action="store_true", help="mostra o plano sem gravar o estado")
    ap.add_argument("--validar", metavar="ARQUIVO", help="valida um analysis-state.json")
    ap.add_argument("--validar-inventarios", metavar="PASTA", help="valida os entrypoints/*.json de um projeto")
    ap.add_argument("--marcar", metavar="ID", help="atualiza uma jornada do backlog (use com --status)")
    ap.add_argument("--status", choices=["pending", "tracing", "traced", "skipped", "failed"],
                    help="novo status da jornada indicada em --marcar")
    ap.add_argument("--spec", help="caminho do spec, relativo à pasta do projeto (exigido em 'traced')")
    ap.add_argument("--custo", type=int, help="tokens gastos na jornada — calibra a estimativa das próximas")
    ap.add_argument("--motivo", help="motivo da exclusão (exigido em 'skipped')")
    args = ap.parse_args()

    if args.validar:
        return validar(pathlib.Path(args.validar))
    if args.validar_inventarios:
        return validar_inventarios(pathlib.Path(args.validar_inventarios))
    if not args.docs:
        ap.error("informe a pasta do projeto em docs/ ou use --validar")

    docs_projeto = pathlib.Path(args.docs)
    if not docs_projeto.is_dir():
        print(f"diretório não encontrado: {docs_projeto}", file=sys.stderr)
        return 1

    if args.marcar:
        if not args.status:
            ap.error("--marcar exige --status")
        return marcar(docs_projeto, args.marcar, args.status, args.spec, args.custo, args.motivo)

    doc, problemas = planejar(docs_projeto, args.cota, args.teto)
    for p in problemas:
        print(f"[AVISO] {p}", file=sys.stderr)
    if not args.dry_run:
        destino = docs_projeto / "analysis-state.json"
        destino.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[gravado] {destino}\n")
    print(tabela(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
