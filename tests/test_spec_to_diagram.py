"""spec_to_diagram.py — renderização determinística.

O diagrama **nunca** é escrito à mão; o `check_docs.py` compara o bloco colado no
Markdown com o que este gerador produz hoje. Se a renderização mudar sem querer,
toda a documentação já publicada passa a acusar defasagem — por isso a saída é
travada em golden file.
"""
from __future__ import annotations

import json

import pytest

from conftest import DIAGRAM, GOLDEN, rodar

SPEC_RICO = GOLDEN / "fluxo-rico.spec.json"


def _spec() -> dict:
    return json.loads(SPEC_RICO.read_text(encoding="utf-8"))


def test_mermaid_bate_com_o_golden():
    esperado = (GOLDEN / "fluxo-rico.mermaid.txt").read_text(encoding="utf-8").strip()
    r = rodar(DIAGRAM, SPEC_RICO)
    assert r.code == 0
    assert r.out.strip() == esperado, "a renderização Mermaid mudou — atualize o golden de propósito, nunca por acidente"


def test_plantuml_bate_com_o_golden():
    esperado = (GOLDEN / "fluxo-rico.plantuml.txt").read_text(encoding="utf-8").strip()
    r = rodar(DIAGRAM, "--format", "plantuml", SPEC_RICO)
    assert r.code == 0
    assert r.out.strip() == esperado


def test_tipos_de_mensagem_viram_setas_distintas():
    saida = rodar(DIAGRAM, SPEC_RICO).out
    assert "usuario->>api" in saida          # synchronous
    assert "api-)fila" in saida              # asynchronous — não pode virar seta cheia
    assert "api-->>usuario" in saida         # return
    assert "worker-xworker" in saida         # destroy


def test_escape_de_caracteres_que_quebram_mermaid():
    """';' encerra statement e '#' abre entidade HTML no Mermaid: ambos precisam sair."""
    saida = rodar(DIAGRAM, SPEC_RICO).out
    assert "API, de Pedidos ＃1" in saida
    assert ";" not in saida


def test_fragmento_sem_mensagens_nao_vira_caixa():
    saida = rodar(DIAGRAM, SPEC_RICO).out
    assert "fragmento vazio" not in saida


def test_condicao_do_primeiro_ramo_nao_some():
    """Com label no fragmento, a condição do primeiro ramo já sumiu do diagrama
    uma vez: o leitor via 'alt cupom aplicável?' e o 403 sem saber qual caso."""
    saida = rodar(DIAGRAM, SPEC_RICO).out
    assert "alt cupom aplicável? — cupom válido" in saida


def test_ramo_else_nao_repete_a_palavra_else():
    saida = rodar(DIAGRAM, SPEC_RICO).out
    assert "\n    else\n" in saida and "else else" not in saida


@pytest.mark.xfail(strict=True, reason="bug latente conhecido: 'loop'/'opt' com 2+ ramos "
                                       "emitem 'else', que o Mermaid não aceita nesses blocos")
def test_loop_com_dois_ramos_nao_deveria_emitir_else():
    spec = _spec()
    spec["messages"] = [{"fragment": {"type": "loop", "label": "tentativas", "branches": [
        {"condition": "primeira", "messages": [
            {"from": "api", "to": "banco", "label": "a", "type": "synchronous"}]},
        {"condition": "retry", "messages": [
            {"from": "api", "to": "banco", "label": "b", "type": "synchronous"}]},
    ]}}]
    import conftest
    saida = conftest.render(spec)
    dentro_do_loop = saida.split("loop tentativas")[1]
    assert "else" not in dentro_do_loop
