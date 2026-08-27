"""Ferramentas da avaliação de segurança.

Cobertura deliberadamente rasa: o objetivo aqui é travar as três garantias que o
CLAUDE.md declara como bloqueantes — referência normativa conferida, evidência que
se confronta com o código, e consulta externa opt-in. O conteúdo do relatório é
julgamento do agente, não contrato de script.
"""
from __future__ import annotations

import json

from conftest import RAIZ, SEC_SCRIPTS, rodar

REPORT = SEC_SCRIPTS / "security_report.py"
ASVS = SEC_SCRIPTS / "asvs_rules.py"
SUPPLY = SEC_SCRIPTS / "supply_chain.py"
EXEMPLO = RAIZ / ".claude" / "skills" / "security-posture" / "references" / "example.findings.json"


def test_exemplo_de_achados_do_repositorio_e_valido():
    """O exemplo é a referência que o agente copia. Se ele quebrar, todo achado
    novo nasce quebrado."""
    r = rodar(REPORT, EXEMPLO, "--validar-apenas")
    assert r.code == 0, r


def test_relatorio_gerado_tem_as_cinco_secoes(tmp_path):
    saida = tmp_path / "relatorio.md"
    r = rodar(REPORT, EXEMPLO, "-o", saida)
    assert r.code == 0, r
    texto = saida.read_text(encoding="utf-8")
    assert texto.count("\n## ") >= 5, texto[:400]


def test_codigo_asvs_inexistente_reprova(tmp_path):
    doc = json.loads(EXEMPLO.read_text(encoding="utf-8"))
    doc["findings"][0]["asvs"] = ["V99.99.99"]
    alvo = tmp_path / "findings.json"
    alvo.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    r = rodar(REPORT, alvo, "--validar-apenas")
    assert r.code == 1, "citar requisito inexistente manda quem corrige procurar a exigência errada"


def test_consulta_ao_catalogo_por_categoria_owasp():
    r = rodar(ASVS, "--owasp", "A05:2025")
    assert r.code == 0, r
    assert "V" in r.out and r.out.strip()


def test_supply_chain_e_offline_por_padrao(tmp_path):
    """Sem --online, nenhum nome de dependência do alvo sai da máquina."""
    (tmp_path / "requirements.txt").write_text("jsonschema==4.20.0\n", encoding="utf-8")
    r = rodar(SUPPLY, tmp_path)
    assert r.code == 0, r
    assert "manifestos: 1" in r.out and "dependências: 1" in r.out
    assert "a base local é semente, não feed" in r.out, "o limite declarado não pode sumir da saída"


def test_saida_json_do_supply_chain_e_fragmento_valido(tmp_path):
    """Os dois scripts precisam compor: a saída do inventário de dependências entra
    direto como fragmento de achados. Enquanto ela carregava um campo fora do schema,
    alguém tinha de editá-la à mão — e o que se edita à mão é o que se perde."""
    (tmp_path / "requirements.txt").write_text("django>=4.2\njsonschema==4.20.0\n", encoding="utf-8")
    destino = tmp_path / "supply.json"
    assert rodar(SUPPLY, tmp_path, "--json", destino).code == 0
    doc = json.loads(destino.read_text(encoding="utf-8"))
    assert doc["supplyChain"]["notAssessable"] == ["django"], "versão em faixa não é avaliável"
    r = rodar(REPORT, destino, "--validar-apenas", "--parte")
    assert r.code == 0, r


def test_relatorio_nao_deixa_dependencia_sem_versao_parecer_limpa(tmp_path):
    doc = json.loads(EXEMPLO.read_text(encoding="utf-8"))
    doc["supplyChain"] = {"manifests": ["requirements.txt"], "dependencies": 30,
                          "database": "semente local", "advisories": [],
                          "notAssessable": ["django", "celery"]}
    alvo = tmp_path / "findings.json"
    alvo.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    saida = tmp_path / "rel.md"
    assert rodar(REPORT, alvo, "-o", saida).code == 0
    texto = saida.read_text(encoding="utf-8")
    assert "2 sem versão fixada (não avaliáveis)" in texto
    assert "ausência de resposta, não ausência de risco" in texto
