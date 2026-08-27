"""plan_analysis.py — o gate de orçamento e o estado que sobrevive à sessão.

Duas coisas precisam ser verdade, sempre:

1. **Nada sai do plano em silêncio.** Toda jornada excluída carrega o motivo, e o
   relatório soma os motivos. Exclusão sem motivo lê como cobertura.
2. **Replanejar não apaga trabalho.** Reduzir a cota depois de rastrear não pode rebaixar
   uma jornada já rastreada — o contexto gasto nela não volta.
"""
from __future__ import annotations

import json
import pathlib

import pytest

from conftest import RAIZ, rodar

PLAN = RAIZ / ".claude" / "skills" / "flow-mapping" / "scripts" / "plan_analysis.py"


def ep(ident, referencia, *, kind="http", categoria=None, crit=None, linha=5):
    e = {"id": ident, "kind": kind, "reference": referencia,
         "source": {"file": "app/views.py", "line": linha, "excerpt": "@route"}}
    if categoria:
        e["category"] = categoria
    if crit:
        e["criticality"] = crit
    return e


def montar(docs_projeto: pathlib.Path, modulos: dict[str, list[dict]],
           *, criticidades: dict[str, str] | None = None, com_mapa: bool = True) -> pathlib.Path:
    docs_projeto.mkdir(parents=True, exist_ok=True)
    projeto = {"name": "Alvo", "slug": docs_projeto.name, "root": "/tmp/alvo"}
    if com_mapa:
        (docs_projeto / "modules.json").write_text(json.dumps({
            "schemaVersion": "1.0", "project": projeto,
            "detection": {"tool": "teste", "method": ["manifest"], "boundaryFound": True},
            "modules": [{"id": mid, "name": mid.title(), "paths": [mid], "kind": "django-app",
                         "confidence": "high", "criticality": (criticidades or {}).get(mid, "medium"),
                         "evidence": [{"file": "settings.py", "line": 1, "excerpt": mid}]}
                        for mid in modulos],
        }, ensure_ascii=False), encoding="utf-8")
    pasta = docs_projeto / "entrypoints"
    pasta.mkdir(exist_ok=True)
    for mid, eps in modulos.items():
        (pasta / f"{mid}.json").write_text(json.dumps({
            "schemaVersion": "1.0", "project": projeto, "module": mid,
            "scan": {"by": "teste", "method": ["grep-heuristic"]},
            "entrypoints": eps,
        }, ensure_ascii=False), encoding="utf-8")
    return docs_projeto


def estado(docs_projeto: pathlib.Path) -> dict:
    return json.loads((docs_projeto / "analysis-state.json").read_text(encoding="utf-8"))


@pytest.fixture
def projeto(tmp_path):
    return montar(tmp_path / "docs" / "alvo", {
        "cobranca": [
            ep("get-faturas", "GET /faturas", categoria="read"),
            ep("post-fatura", "POST /faturas", categoria="domain-write", crit="critical"),
            ep("job-vencidas", "cobranca.vencidas", kind="scheduled-job", categoria="job"),
            ep("post-estorno", "POST /faturas/{id}/estorno", categoria="domain-write", crit="high"),
            ep("get-fatura", "GET /faturas/{id}", categoria="read"),
        ],
        "identidade": [
            ep("post-login", "POST /login", categoria="auth", crit="critical"),
            ep("get-perfil", "GET /perfil", categoria="read"),
        ],
    }, criticidades={"identidade": "critical", "cobranca": "high"})


# ------------------------------------------------------------------- ordenação

def test_ordem_segue_a_prioridade_declarada_na_skill(projeto):
    """auth > domain-write > integration > read > job — e criticidade dentro da categoria."""
    rodar(PLAN, projeto)
    js = {j["id"]: j for j in estado(projeto)["journeys"]}
    cobranca = sorted([j for j in js.values() if j["module"] == "cobranca"], key=lambda x: x["rank"])
    assert [j["id"] for j in cobranca] == [
        "cobranca-post-fatura",      # domain-write critical
        "cobranca-post-estorno",     # domain-write high
        "cobranca-get-fatura",       # read (desempate por id)
        "cobranca-get-faturas",      # read
        "cobranca-job-vencidas",     # job
    ]
    assert js["identidade-post-login"]["rank"] == 1


def test_categoria_derivada_do_verbo_quando_ninguem_classificou(tmp_path):
    p = montar(tmp_path / "docs" / "alvo", {"vendas": [
        ep("cria", "POST /pedidos"), ep("lista", "GET /pedidos"),
        ep("consome", "pedido.criado", kind="queue-consumer"),
    ]})
    r = rodar(PLAN, p)
    js = {j["id"]: j for j in estado(p)["journeys"]}
    assert js["vendas-cria"]["category"] == "domain-write"
    assert js["vendas-lista"]["category"] == "read"
    assert js["vendas-consome"]["category"] == "job"
    assert all(j["categoryDerived"] for j in js.values())
    assert "categoria DERIVADA" in r.out, "derivar é palpite estrutural; precisa aparecer no relatório"


# ----------------------------------------------------------------------- cota

def test_cota_por_modulo_corta_o_excedente_com_motivo(projeto):
    rodar(PLAN, projeto, "--cota", "2")
    js = estado(projeto)["journeys"]
    ativos = [j for j in js if j["status"] == "pending"]
    puladas = [j for j in js if j["status"] == "skipped"]
    assert len(ativos) == 4, "2 por módulo × 2 módulos"
    assert len(puladas) == 3
    assert all(j["skipReason"] for j in puladas)
    assert any("fora da cota do módulo" in j["skipReason"] for j in puladas)


def test_teto_global_corta_depois_da_cota(projeto):
    rodar(PLAN, projeto, "--cota", "4", "--teto", "3")
    js = estado(projeto)["journeys"]
    assert sum(1 for j in js if j["status"] == "pending") == 3
    assert any("fora do teto global" in (j["skipReason"] or "") for j in js)


def test_modulo_critico_ganha_a_frente_no_teto(projeto):
    """Com teto apertado, o módulo crítico não pode ser o que sobra de fora."""
    rodar(PLAN, projeto, "--teto", "2")
    ativos = [j for j in estado(projeto)["journeys"] if j["status"] == "pending"]
    assert ativos[0]["module"] == "identidade"


def test_relatorio_soma_os_motivos_de_exclusao(projeto):
    r = rodar(PLAN, projeto, "--cota", "1")
    assert "fora do plano, por motivo:" in r.out
    assert "custo estimado do plano" in r.out


# ---------------------------------------------------------------- retomada

def test_replanejar_preserva_jornada_ja_rastreada(projeto):
    rodar(PLAN, projeto)
    st = estado(projeto)
    alvo = next(j for j in st["journeys"] if j["id"] == "cobranca-post-fatura")
    alvo["status"] = "traced"
    alvo["spec"] = "sequence/specs/cobranca-post-fatura.spec.json"
    alvo["costTokens"] = 38000
    (projeto / "analysis-state.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")

    rodar(PLAN, projeto, "--cota", "1")          # cota reduzida depois do trabalho feito
    js = {j["id"]: j for j in estado(projeto)["journeys"]}
    mantida = js["cobranca-post-fatura"]
    assert mantida["status"] == "traced"
    assert mantida["spec"].endswith("cobranca-post-fatura.spec.json")
    assert mantida["costTokens"] == 38000
    assert mantida["skipReason"] is None


def test_estimativa_calibra_com_o_custo_medido(projeto):
    rodar(PLAN, projeto)
    st = estado(projeto)
    assert "padrão (não medido)" in st["budget"]["estimateBasis"]
    for j, custo in zip(st["journeys"][:3], (20000, 22000, 24000)):
        j["status"], j["costTokens"] = "traced", custo
        j["spec"] = "sequence/specs/x.spec.json"
    (projeto / "analysis-state.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")

    r = rodar(PLAN, projeto)
    novo = estado(projeto)["budget"]
    assert novo["estimatedTokensPerFlow"] == 22000
    assert "medido em 3 jornada(s)" in novo["estimateBasis"]
    assert "medido em 3" in r.out


def test_planejamento_e_idempotente(projeto):
    rodar(PLAN, projeto)
    antes = (projeto / "analysis-state.json").read_text(encoding="utf-8")
    rodar(PLAN, projeto)
    assert (projeto / "analysis-state.json").read_text(encoding="utf-8") == antes


def test_dry_run_nao_grava(projeto):
    r = rodar(PLAN, projeto, "--dry-run")
    assert r.code == 0
    assert not (projeto / "analysis-state.json").exists()
    assert "cobranca" in r.out


# ---------------------------------------------------------------- cobertura

def test_modulo_sem_ponto_de_entrada_aparece_como_zero(tmp_path):
    """O módulo sem jornada é a informação que faltava: sem ele, '8 fluxos' não tem
    denominador."""
    p = montar(tmp_path / "docs" / "alvo", {"vendas": [ep("cria", "POST /pedidos")]})
    mapa = json.loads((p / "modules.json").read_text(encoding="utf-8"))
    mapa["modules"].append({"id": "relatorios", "name": "Relatórios", "paths": ["relatorios"],
                            "kind": "django-app", "confidence": "high",
                            "evidence": [{"file": "settings.py", "line": 1, "excerpt": "x"}]})
    (p / "modules.json").write_text(json.dumps(mapa, ensure_ascii=False), encoding="utf-8")

    r = rodar(PLAN, p)
    st = estado(p)
    assert st["coverage"]["modulesWithoutJourney"] == 1
    vazio = next(m for m in st["modules"] if m["id"] == "relatorios")
    assert vazio["status"] == "empty" and vazio["journeys"] == 0
    assert "módulos sem jornada nenhuma (1): relatorios" in r.out


def test_projeto_sem_fronteira_de_modulo_registra_a_pergunta(tmp_path):
    p = tmp_path / "docs" / "alvo"
    p.mkdir(parents=True)
    (p / "modules.json").write_text(json.dumps({
        "schemaVersion": "1.0",
        "project": {"name": "Alvo", "slug": "alvo", "root": "/tmp/alvo"},
        "detection": {"tool": "t", "method": ["manifest"], "boundaryFound": False},
        "modules": [],
    }, ensure_ascii=False), encoding="utf-8")
    (p / "entrypoints").mkdir()
    (p / "entrypoints" / "entrypoints.json").write_text(json.dumps({
        "schemaVersion": "1.0", "project": {"name": "Alvo", "slug": "alvo", "root": "/tmp/alvo"},
        "scan": {"method": ["grep-heuristic"]}, "entrypoints": [ep("cria", "POST /x")],
    }, ensure_ascii=False), encoding="utf-8")
    rodar(PLAN, p)
    st = estado(p)
    assert any("sem fronteira de módulo" in q for q in st["openQuestions"])


# ---------------------------------------------------------------- validação

def test_estado_gerado_valida(projeto):
    rodar(PLAN, projeto)
    r = rodar(PLAN, "--validar", projeto / "analysis-state.json")
    assert r.code == 0, r
    assert "[OK]" in r.out


def test_validador_pega_pulada_sem_motivo(projeto):
    rodar(PLAN, projeto, "--cota", "1")
    st = estado(projeto)
    next(j for j in st["journeys"] if j["status"] == "skipped")["skipReason"] = None
    (projeto / "analysis-state.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    r = rodar(PLAN, "--validar", projeto / "analysis-state.json")
    assert r.code == 1 and "exclusão silenciosa" in r.out


def test_validador_pega_mesmo_ponto_de_entrada_em_duas_jornadas(projeto):
    """A regra de desempate da arquitetura: a jornada pertence ao módulo do seu ponto de
    entrada. Duplicar o mesmo fluxo em dois módulos é o erro clássico deste desenho."""
    rodar(PLAN, projeto)
    st = estado(projeto)
    st["journeys"][1]["entrypoints"] = st["journeys"][0]["entrypoints"]
    (projeto / "analysis-state.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    r = rodar(PLAN, "--validar", projeto / "analysis-state.json")
    assert r.code == 1 and "duas jornadas ativas" in r.out


def test_validador_pega_traced_sem_spec(projeto):
    rodar(PLAN, projeto)
    st = estado(projeto)
    st["journeys"][0]["status"] = "traced"
    (projeto / "analysis-state.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    r = rodar(PLAN, "--validar", projeto / "analysis-state.json")
    assert r.code == 1 and "sem 'spec'" in r.out


def test_validador_pega_modulo_inexistente(projeto):
    rodar(PLAN, projeto)
    st = estado(projeto)
    st["journeys"][0]["module"] = "modulo-fantasma"
    (projeto / "analysis-state.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    r = rodar(PLAN, "--validar", projeto / "analysis-state.json")
    assert r.code == 1 and "ausente do modules.json" in r.out


def test_validador_de_inventarios(projeto):
    r = rodar(PLAN, "--validar-inventarios", projeto)
    assert r.code == 0, r
    assert "5 ponto(s) de entrada" in r.out


def test_inventario_com_id_duplicado_reprova(projeto):
    arq = projeto / "entrypoints" / "cobranca.json"
    doc = json.loads(arq.read_text(encoding="utf-8"))
    doc["entrypoints"][1]["id"] = doc["entrypoints"][0]["id"]
    arq.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    r = rodar(PLAN, "--validar-inventarios", projeto)
    assert r.code == 1 and "id duplicado" in r.out


def test_inventario_sem_evidencia_reprova(projeto):
    arq = projeto / "entrypoints" / "identidade.json"
    doc = json.loads(arq.read_text(encoding="utf-8"))
    del doc["entrypoints"][0]["source"]
    arq.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    r = rodar(PLAN, "--validar-inventarios", projeto)
    assert r.code == 1 and "source" in r.out


# ------------------------------------------------- marcação por onda (--marcar)

def test_marcar_jornada_como_rastreada(projeto):
    rodar(PLAN, projeto)
    (projeto / "sequence" / "specs").mkdir(parents=True)
    (projeto / "sequence" / "specs" / "x.spec.json").write_text("{}", encoding="utf-8")
    r = rodar(PLAN, projeto, "--marcar", "identidade-post-login", "--status", "traced",
              "--spec", "sequence/specs/x.spec.json", "--custo", "31000")
    assert r.code == 0, r
    j = next(x for x in estado(projeto)["journeys"] if x["id"] == "identidade-post-login")
    assert j["status"] == "traced" and j["costTokens"] == 31000
    assert "1 rastreada(s)" in r.out


def test_marcar_traced_sem_spec_e_recusado(projeto):
    rodar(PLAN, projeto)
    r = rodar(PLAN, projeto, "--marcar", "identidade-post-login", "--status", "traced")
    assert r.code == 1 and "exige --spec" in r.texto


def test_marcar_skipped_sem_motivo_e_recusado(projeto):
    rodar(PLAN, projeto)
    r = rodar(PLAN, projeto, "--marcar", "identidade-get-perfil", "--status", "skipped")
    assert r.code == 1 and "exige --motivo" in r.texto


def test_marcar_jornada_inexistente_falha(projeto):
    rodar(PLAN, projeto)
    r = rodar(PLAN, projeto, "--marcar", "nao-existe", "--status", "failed")
    assert r.code == 1 and "não existe no backlog" in r.texto


def test_marcacao_recalcula_contadores_do_modulo(projeto):
    rodar(PLAN, projeto)
    (projeto / "sequence" / "specs").mkdir(parents=True)
    (projeto / "sequence" / "specs" / "x.spec.json").write_text("{}", encoding="utf-8")
    rodar(PLAN, projeto, "--marcar", "cobranca-post-fatura", "--status", "traced",
          "--spec", "sequence/specs/x.spec.json")
    m = next(x for x in estado(projeto)["modules"] if x["id"] == "cobranca")
    assert m["traced"] == 1 and m["status"] == "in-progress"


def test_trava_impede_marcacao_concorrente(projeto):
    """Duas marcações simultâneas sem trava perdem uma das duas em silêncio, e o backlog
    passa a mentir sobre o que foi feito."""
    rodar(PLAN, projeto)
    (projeto / "analysis-state.lock").write_text("99999", encoding="utf-8")
    r = rodar(PLAN, projeto, "--marcar", "identidade-post-login", "--status", "failed",
              env={"RE_LOCK_TIMEOUT": "0.2"})
    assert r.code == 1 and "travado" in r.texto
