"""Segurança por módulo — o denominador da avaliação e a fusão dos fragmentos.

"33 achados" não diz quanto do sistema foi olhado. Três situações precisam ser
distinguíveis no relatório: módulo avaliado com achado, módulo **avaliado sem achado**
e módulo **não avaliado**. A terceira é a que some quando ninguém a declara.
"""
from __future__ import annotations

import json
import pathlib

import pytest

from conftest import RAIZ, SEC_SCRIPTS, rodar

REPORT = SEC_SCRIPTS / "security_report.py"
MERGE = SEC_SCRIPTS / "merge_findings.py"
EXEMPLO = RAIZ / ".claude" / "skills" / "security-posture" / "references" / "example.findings.json"


def base_doc() -> dict:
    return json.loads(EXEMPLO.read_text(encoding="utf-8"))


@pytest.fixture
def projeto(tmp_path):
    """docs/alvo/ com modules.json e a pasta security/."""
    p = tmp_path / "docs" / "alvo"
    (p / "security" / "parts").mkdir(parents=True)
    (p / "modules.json").write_text(json.dumps({
        "schemaVersion": "1.0",
        "project": {"name": "Alvo", "slug": "alvo", "root": "/tmp/alvo"},
        "detection": {"tool": "t", "method": ["manifest"], "boundaryFound": True},
        "modules": [{"id": m, "name": m.title(), "paths": [m], "kind": "django-app",
                     "confidence": "high",
                     "evidence": [{"file": "s.py", "line": 1, "excerpt": m}]}
                    for m in ("cobranca", "identidade", "relatorios")],
    }, ensure_ascii=False), encoding="utf-8")
    return p


def gravar(projeto: pathlib.Path, doc: dict, nome: str = "findings.json") -> pathlib.Path:
    alvo = projeto / "security" / nome
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return alvo


# --------------------------------------------------------------- validação

def test_modulo_inexistente_reprova(projeto):
    doc = base_doc()
    doc["findings"][0]["module"] = "modulo-fantasma"
    r = rodar(REPORT, gravar(projeto, doc), "--validar-apenas")
    assert r.code == 1
    assert "não existe no modules.json" in r.texto


def test_1_1_exige_situacao_declarada_para_cada_modulo(projeto):
    """Módulo que não aparece em lugar nenhum é exclusão silenciosa."""
    doc = base_doc()
    doc["findingsVersion"] = "1.1"
    doc["findings"][0]["module"] = "cobranca"
    r = rodar(REPORT, gravar(projeto, doc), "--validar-apenas")
    assert r.code == 1
    assert "sem situação declarada" in r.texto
    assert "identidade" in r.texto and "relatorios" in r.texto


def test_1_1_passa_quando_todos_tem_situacao(projeto):
    doc = base_doc()
    doc["findingsVersion"] = "1.1"
    doc["findings"][0]["module"] = "cobranca"
    doc["provenance"]["modulesAssessed"] = ["cobranca", "identidade"]
    doc["provenance"]["modulesNotAssessed"] = [{"id": "relatorios", "reason": "fora do orçamento"}]
    r = rodar(REPORT, gravar(projeto, doc), "--validar-apenas")
    assert r.code == 0, r
    assert "2 de 3 módulo(s) avaliado(s)" in r.out


def test_1_0_nao_e_cobrado_pela_cobertura(projeto):
    """Compatibilidade: avaliação anterior ao campo continua válida."""
    doc = base_doc()
    doc["findings"][0]["module"] = "cobranca"
    assert rodar(REPORT, gravar(projeto, doc), "--validar-apenas").code == 0


# ----------------------------------------------------------------- relatório

def relatorio(projeto: pathlib.Path, doc: dict, tmp_path) -> str:
    saida = tmp_path / "rel.md"
    r = rodar(REPORT, gravar(projeto, doc), "-o", saida)
    assert r.code == 0, r
    return saida.read_text(encoding="utf-8")


def test_relatorio_traz_cobertura_por_modulo(projeto, tmp_path):
    doc = base_doc()
    doc["findingsVersion"] = "1.1"
    doc["findings"][0]["module"] = "cobranca"
    doc["provenance"]["modulesAssessed"] = ["cobranca", "identidade"]
    doc["provenance"]["modulesNotAssessed"] = [{"id": "relatorios", "reason": "sem orçamento nesta rodada"}]
    t = relatorio(projeto, doc, tmp_path)
    assert "**Cobertura por módulo** | **2 de 3** avaliados" in t
    assert "### Achados por módulo" in t
    assert "avaliado, nenhum achado" in t, "módulo varrido sem achado não pode parecer não avaliado"
    assert "**não avaliado** — sem orçamento nesta rodada" in t
    assert "Módulos não avaliados (1 de 3)" in t


def test_achado_sem_modulo_nao_conta_para_ninguem(projeto, tmp_path):
    doc = base_doc()
    doc["findingsVersion"] = "1.1"
    doc["provenance"]["modulesAssessed"] = ["cobranca"]
    doc["provenance"]["modulesNotAssessed"] = [
        {"id": "identidade", "reason": "x"}, {"id": "relatorios", "reason": "y"}]
    t = relatorio(projeto, doc, tmp_path)
    assert "_sem módulo declarado_" in t
    assert "não contam para a cobertura de módulo nenhum" in t


def test_sem_mapa_de_modulos_o_relatorio_nao_muda(tmp_path):
    """Alvo sem decomposição continua gerando o relatório de sempre — nada de seção vazia."""
    saida = tmp_path / "rel.md"
    r = rodar(REPORT, EXEMPLO, "-o", saida)
    assert r.code == 0, r
    t = saida.read_text(encoding="utf-8")
    assert "Cobertura por módulo" not in t and "Achados por módulo" not in t


# --------------------------------------------------------------------- fusão

def fragmento(projeto: pathlib.Path, nome: str, **campos) -> pathlib.Path:
    doc = base_doc()
    doc.update(campos)
    alvo = projeto / "security" / "parts" / f"{nome}.json"
    alvo.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return alvo


def test_fusao_junta_fragmentos(projeto):
    base = base_doc()
    a, b = base_doc(), base_doc()
    a["findings"] = [dict(base["findings"][0], id="COB-001", module="cobranca")]
    b["findings"] = [dict(base["findings"][1], id="IDE-001", module="identidade")]
    b["recommendations"] = []
    for nome, doc in (("cobranca", a), ("identidade", b)):
        (projeto / "security" / "parts" / f"{nome}.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    saida = projeto / "security" / "findings.json"
    r = rodar(MERGE, projeto / "security" / "parts", "-o", saida)
    assert r.code == 0, r
    fundido = json.loads(saida.read_text(encoding="utf-8"))
    assert [f["id"] for f in fundido["findings"]] == ["COB-001", "IDE-001"]
    assert "2 fragmento(s)" in r.texto


def test_fusao_recusa_id_repetido_entre_analistas(projeto):
    """Dois analistas chegam em SEC-001 sozinhos; juntar à mão perderia um dos dois."""
    for nome in ("cobranca", "identidade"):
        fragmento(projeto, nome)
    r = rodar(MERGE, projeto / "security" / "parts", "-o", projeto / "security" / "findings.json")
    assert r.code == 1
    assert "dois analistas usaram o mesmo id" in r.texto
    assert not (projeto / "security" / "findings.json").exists()


def test_fusao_recusa_rodadas_diferentes(projeto):
    a = base_doc()
    b = base_doc()
    b["findings"] = [dict(b["findings"][0], id="OUTRO-001")]
    b["recommendations"] = []
    b["provenance"] = dict(b["provenance"], commit="0" * 40)
    a["provenance"] = dict(a["provenance"], commit="abc1234")
    for nome, doc in (("a", a), ("b", b)):
        (projeto / "security" / "parts" / f"{nome}.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    r = rodar(MERGE, projeto / "security" / "parts")
    assert r.code == 1
    assert "fragmentos de rodadas diferentes não se fundem" in r.texto


def test_fusao_recusa_alvo_divergente(projeto):
    a = base_doc()
    b = base_doc()
    b["findings"] = [dict(b["findings"][0], id="OUTRO-001")]
    b["recommendations"] = []
    b["target"] = dict(b["target"], exposure="local")
    for nome, doc in (("a", a), ("b", b)):
        (projeto / "security" / "parts" / f"{nome}.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    r = rodar(MERGE, projeto / "security" / "parts")
    assert r.code == 1
    assert "precisam descrever o mesmo alvo" in r.texto


def test_fusao_une_cobertura_e_pega_contradicao(projeto):
    a, b = base_doc(), base_doc()
    a["findings"] = [dict(a["findings"][0], id="COB-001", module="cobranca")]
    b["findings"] = [dict(b["findings"][1], id="IDE-001", module="identidade")]
    b["recommendations"] = []
    a["provenance"] = dict(a["provenance"], modulesAssessed=["cobranca"])
    b["provenance"] = dict(b["provenance"], modulesAssessed=["identidade"],
                           modulesNotAssessed=[{"id": "cobranca", "reason": "não olhei"}])
    for nome, doc in (("a", a), ("b", b)):
        (projeto / "security" / "parts" / f"{nome}.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    r = rodar(MERGE, projeto / "security" / "parts")
    assert r.code == 1
    assert "aparece como avaliado E como não avaliado" in r.texto


def test_fusao_valida_o_conjunto_nao_so_as_partes(projeto):
    """Fragmento válido isolado não garante conjunto válido: o mínimo de três
    recomendações só é verificável depois de juntar."""
    a = base_doc()
    a["findings"] = [dict(a["findings"][0], id="COB-001", module="modulo-fantasma")]
    (projeto / "security" / "parts" / "a.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
    r = rodar(MERGE, projeto / "security" / "parts", "-o", projeto / "security" / "findings.json")
    assert r.code == 1
    assert "fundido:" in r.texto and "não existe no modules.json" in r.texto


def test_fragmento_parcial_e_validavel_sozinho(projeto):
    """Cada analista confere o próprio trabalho: sem isso, um ASVS inexistente só
    apareceria na fusão, sem dizer de quem era o fragmento."""
    doc = base_doc()
    parcial = {"findings": [dict(doc["findings"][0], id="COB-001", module="cobranca")],
               "controls": doc["controls"][:1]}
    arq = projeto / "security" / "parts" / "cobranca.json"
    arq.write_text(json.dumps(parcial, ensure_ascii=False), encoding="utf-8")
    assert rodar(REPORT, arq, "--validar-apenas").code == 1, "sem --parte, faltam campos do fundido"
    r = rodar(REPORT, arq, "--validar-apenas", "--parte")
    assert r.code == 0, r


def test_fragmento_com_asvs_inexistente_reprova_no_proprio_fragmento(projeto):
    doc = base_doc()
    parcial = {"findings": [dict(doc["findings"][0], id="COB-001", asvs=["V99.99.99"])]}
    arq = projeto / "security" / "parts" / "cobranca.json"
    arq.write_text(json.dumps(parcial, ensure_ascii=False), encoding="utf-8")
    assert rodar(REPORT, arq, "--validar-apenas", "--parte").code == 1


def test_parte_sozinho_nao_gera_relatorio(projeto):
    arq = projeto / "security" / "parts" / "x.json"
    arq.write_text(json.dumps({"findings": []}, ensure_ascii=False), encoding="utf-8")
    r = rodar(REPORT, arq, "--parte")
    assert r.code == 1 and "não vira relatório" in r.texto


def test_avaliacao_1_0_nao_afirma_zero_modulos_avaliados(projeto, tmp_path):
    """Quem não registrou módulo não avaliou zero módulos: não registrou. Afirmar
    '0 de 12 avaliados' seria dizer o que não se sabe."""
    doc = base_doc()                      # 1.0, sem module em achado nenhum
    t = relatorio(projeto, doc, tmp_path)
    assert "**não declarada**" in t
    assert "0 de 3" not in t
    assert "Achados por módulo" not in t
    assert "não é possível dizer quanto do sistema foi olhado" in t
