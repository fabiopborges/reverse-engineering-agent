"""coverage.py — o denominador.

A pergunta que a análise anterior não respondia com número era "8 fluxos de quantos?".
Este bloco responde, e é gerado — nunca escrito à mão, como todo diagrama aqui.
"""
from __future__ import annotations

import json
import pathlib

import pytest

from conftest import RAIZ, escrever_spec, rodar, spec_base

COV = RAIZ / ".claude" / "skills" / "flow-mapping" / "scripts" / "coverage.py"
BEGIN = "<!-- BEGIN:auto-coverage -->"


def mapa(projeto: pathlib.Path, modulos: list[dict], *, boundary: bool = True) -> None:
    projeto.mkdir(parents=True, exist_ok=True)
    (projeto / "modules.json").write_text(json.dumps({
        "schemaVersion": "1.0",
        "project": {"name": "Alvo", "slug": projeto.name, "root": "/tmp/alvo"},
        "detection": {"tool": "teste", "method": ["manifest"], "boundaryFound": boundary},
        "modules": [{"id": m["id"], "name": m.get("name", m["id"].title()), "paths": [m["id"]],
                     "kind": "dotnet-project", "confidence": "high",
                     "criticality": m.get("criticality", "medium"),
                     "dependsOn": m.get("dependsOn", []),
                     "evidence": [{"file": "x.sln", "line": 1, "excerpt": m["id"]}]}
                    for m in modulos],
    }, ensure_ascii=False), encoding="utf-8")


def com_spec(docs: pathlib.Path, alvo, ident: str, modulo: str | None, slug: str) -> None:
    spec = spec_base(alvo, ident=ident, slug=slug, versao="1.2" if modulo else "1.1")
    if modulo:
        spec["module"] = {"id": modulo, "name": modulo.title()}
    escrever_spec(docs, spec)


def texto(projeto: pathlib.Path) -> str:
    return (projeto / "sequence" / "ANALISE.md").read_text(encoding="utf-8")


@pytest.fixture
def projeto(tmp_path, alvo):
    docs = tmp_path / "docs"
    p = docs / "alvo"
    mapa(p, [{"id": "cobranca", "criticality": "critical", "dependsOn": ["nucleo"]},
             {"id": "catalogo"}, {"id": "nucleo"}])
    com_spec(docs, alvo, "emissao-fatura", "cobranca", "alvo")
    com_spec(docs, alvo, "estorno", "cobranca", "alvo")
    return p


def test_tabela_traz_o_denominador(projeto):
    r = rodar(COV, projeto)
    assert r.code == 0, r
    t = texto(projeto)
    assert "| Cobranca | `cobranca` | crítica |" in t
    assert "**1 de 3 módulos com ao menos um fluxo**" in t


def test_modulos_sem_fluxo_sao_declarados(projeto):
    rodar(COV, projeto)
    t = texto(projeto)
    assert "2 módulo(s) sem nenhum fluxo rastreado:" in t
    assert "`catalogo`" in t and "`nucleo`" in t
    assert "para não ser confundido com cobertura completa" in t


def test_fluxo_sem_modulo_nao_conta_para_ninguem(projeto, alvo):
    com_spec(projeto.parent, alvo, "orfao", None, "alvo")
    rodar(COV, projeto)
    assert "1 fluxo(s) sem módulo declarado:" in texto(projeto)
    assert "`orfao`" in texto(projeto)



def test_diagrama_de_dependencias_e_gerado(projeto):
    rodar(COV, projeto)
    t = texto(projeto)
    assert "```mermaid" in t and "graph LR" in t
    assert "m_cobranca --> m_nucleo" in t
    assert ":::semfluxo" in t, "módulo sem fluxo precisa ser distinguível no mapa"


def test_sem_aresta_explica_em_vez_de_desenhar_caixas_soltas(tmp_path, alvo):
    p = tmp_path / "docs" / "alvo"
    mapa(p, [{"id": "a"}, {"id": "b"}])
    com_spec(tmp_path / "docs", alvo, "fluxo-a", "a", "alvo")
    rodar(COV, p)
    t = texto(p)
    assert "Nenhuma dependência declarada entre os módulos" in t
    assert "```mermaid" not in t


def test_muitos_modulos_viram_camadas(tmp_path, alvo):
    """Grafo solto com 56 nós é ilegível; agrupar por profundidade é a leitura que interessa."""
    p = tmp_path / "docs" / "alvo"
    modulos = [{"id": f"mod-{i:02d}", "dependsOn": ["base"] if i else []} for i in range(18)]
    modulos.append({"id": "base"})
    mapa(p, modulos)
    com_spec(tmp_path / "docs", alvo, "fluxo-x", "base", "alvo")
    rodar(COV, p)
    t = texto(p)
    assert 'subgraph camada0["camada 0"]' in t
    assert 'subgraph camada1["camada 1"]' in t


def test_ciclo_entre_modulos_e_reportado(tmp_path, alvo):
    p = tmp_path / "docs" / "alvo"
    mapa(p, [{"id": "a", "dependsOn": ["b"]}, {"id": "b", "dependsOn": ["a"]}])
    com_spec(tmp_path / "docs", alvo, "fluxo-a", "a", "alvo")
    rodar(COV, p)
    t = texto(p)
    assert "Ciclo(s) de dependência entre módulos:" in t
    assert "fronteira no lugar errado" in t


def test_motivos_de_exclusao_do_backlog_aparecem(projeto):
    (projeto / "analysis-state.json").write_text(json.dumps({
        "schemaVersion": "1.0",
        "project": {"name": "Alvo", "slug": "alvo", "root": "/tmp/alvo"},
        "budget": {"flowsPerModule": 4, "flowsTotal": 40},
        "modules": [{"id": "cobranca", "status": "in-progress", "entrypoints": 9, "journeys": 9}],
        "journeys": [{"id": f"j{i}", "entrypoints": [f"cobranca/e{i}"], "status": "skipped",
                      "skipReason": "fora da cota do módulo (posição 5 de 9, cota 4)"}
                     for i in range(3)],
    }, ensure_ascii=False), encoding="utf-8")
    rodar(COV, projeto)
    t = texto(projeto)
    assert "Jornadas fora do plano, por motivo" in t
    assert "| fora da cota do módulo | 3 |" in t
    assert "| 9 | 9 | 2 | 22% |" in t, "percentual vem do backlog, não do número de specs"


def test_projeto_sem_fronteira_diz_isso(tmp_path, alvo):
    p = tmp_path / "docs" / "alvo"
    mapa(p, [], boundary=False)
    com_spec(tmp_path / "docs", alvo, "fluxo-a", None, "alvo")
    rodar(COV, p)
    assert "não tem fronteira de módulo declarada" in texto(p)


def test_sem_modules_json_manda_rodar_re_modules(tmp_path, alvo):
    p = tmp_path / "docs" / "alvo"
    com_spec(tmp_path / "docs", alvo, "fluxo-a", None, "alvo")
    rodar(COV, p)
    assert "Rode `/re-modules`" in texto(p)


def test_check_falha_quando_defasado_e_nao_escreve(projeto):
    r = rodar(COV, "--check", projeto)
    assert r.code == 1
    assert "[DEFASADO]" in r.out
    assert not (projeto / "sequence" / "ANALISE.md").exists()


def test_check_passa_depois_de_gerar(projeto):
    rodar(COV, projeto)
    assert rodar(COV, "--check", projeto).code == 0


def test_texto_a_mao_fora_dos_marcadores_sobrevive(projeto):
    analise = projeto / "sequence" / "ANALISE.md"
    analise.write_text("# Log\n\nEscopo escrito à mão.\n\n" + BEGIN + "\nvelho\n"
                       "<!-- END:auto-coverage -->\n\nLimitações escritas à mão.\n", encoding="utf-8")
    rodar(COV, projeto)
    t = texto(projeto)
    assert "Escopo escrito à mão." in t and "Limitações escritas à mão." in t
    assert "velho" not in t


def test_geracao_e_idempotente(projeto):
    rodar(COV, projeto)
    antes = texto(projeto)
    rodar(COV, projeto)
    assert texto(projeto) == antes
