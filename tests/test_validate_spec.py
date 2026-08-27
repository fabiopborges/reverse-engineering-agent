"""validate_spec.py — schema e regras semânticas.

Cada teste degrada **uma** coisa do spec base válido e afirma o veredito.
Um teste que falha aqui diz qual regra parou de valer.
"""
from __future__ import annotations

import json

from conftest import VALIDATE, escrever_spec, rodar, spec_base


def test_spec_valido_passa(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    r = rodar(VALIDATE, docs)
    assert r.code == 0, r
    assert "[OK]" in r.out
    assert "0 com falha" in r.out


def test_declara_em_que_modo_rodou(docs, alvo):
    """O defeito que motivou a reescrita foi validar em silêncio. A saída precisa
    dizer qual schema e qual validador rodaram."""
    escrever_spec(docs, spec_base(alvo))
    r = rodar(VALIDATE, docs, "--strict")
    assert r.contem("spec.schema.json", "jsonschema (Draft 2020-12)", "--strict"), r


def test_ator_inexistente_em_mensagem_e_erro(docs, alvo):
    spec = spec_base(alvo)
    spec["messages"][0]["to"] = "fantasma"
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "referencia actor inexistente" in r.out


def test_self_com_from_diferente_de_to_e_erro(docs, alvo):
    spec = spec_base(alvo)
    spec["messages"][1]["to"] = "banco"
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "type 'self' exige from == to" in r.out


def test_mensagem_sem_source_e_erro(docs, alvo):
    spec = spec_base(alvo)
    del spec["messages"][2]["source"]
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "sem 'source'" in r.out


def test_1_1_sem_excerpt_e_erro_item_a_item(docs, alvo):
    spec = spec_base(alvo)
    del spec["messages"][0]["source"]["excerpt"]
    del spec["messages"][1]["source"]["excerpt"]
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert r.out.count("sem 'excerpt'") == 2, r


def test_1_0_sem_excerpt_e_apenas_aviso_agregado(docs, alvo):
    """Compatibilidade declarada no CHANGELOG: specs 1.0 não são reprovados por
    falta de âncora — mas o aviso precisa aparecer, com contagem."""
    spec = spec_base(alvo, versao="1.0")
    for m in spec["messages"]:
        m["source"].pop("excerpt", None)
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 0, r
    assert "5 de 5 mensagens sem 'excerpt'" in r.out
    r_strict = rodar(VALIDATE, docs, "--strict")
    assert r_strict.code == 1, r_strict


def test_slug_do_projeto_precisa_bater_com_a_pasta(docs, alvo):
    spec = spec_base(alvo)
    spec["project"]["slug"] = "outro-projeto"
    escrever_spec(docs, spec, slug="projeto-alvo")
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "não corresponde à pasta" in r.out


def test_id_diferente_do_nome_do_arquivo_e_aviso(docs, alvo):
    escrever_spec(docs, spec_base(alvo), ident="outro-nome")
    r = rodar(VALIDATE, docs)
    assert r.code == 0
    assert "difere do nome do arquivo" in r.out
    assert rodar(VALIDATE, docs, "--strict").code == 1


def test_ator_orfao_e_aviso_e_strict_reprova(docs, alvo):
    spec = spec_base(alvo)
    spec["actors"].append({"id": "fila", "name": "Fila", "type": "queue"})
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 0
    assert "declarado mas nunca usado: 'fila'" in r.out
    assert rodar(VALIDATE, docs, "--strict").code == 1


def test_ator_duplicado_e_erro(docs, alvo):
    spec = spec_base(alvo)
    spec["actors"].append({"id": "api", "name": "API repetida", "type": "service"})
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "actor.id duplicado" in r.out


def test_sem_mensagem_return_e_aviso(docs, alvo):
    spec = spec_base(alvo)
    for m in spec["messages"]:
        if m["type"] == "return":
            m["type"] = "synchronous"
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert "nenhuma mensagem 'return'" in r.out


def test_confianca_baixa_sem_lacunas_e_aviso(docs, alvo):
    spec = spec_base(alvo)
    spec["provenance"]["confidence"] = "low"
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert "confidence 'low' sem 'openQuestions'" in r.out


def test_faixa_de_atores_e_passos(docs, alvo):
    spec = spec_base(alvo)
    spec["messages"] = spec["messages"][:2]          # 2 passos, abaixo do mínimo
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert "2 passos — fora da faixa recomendada" in r.out


def test_campo_desconhecido_reprova_no_schema(docs, alvo):
    spec = spec_base(alvo)
    spec["modulo"] = "faturamento"       # ainda não existe no schema 1.1
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "schema @" in r.out


def test_json_invalido_reprova_sem_explodir(docs, alvo):
    destino = escrever_spec(docs, spec_base(alvo))
    destino.write_text("{ isto não é json", encoding="utf-8")
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "JSON inválido" in r.out


def test_mesmo_ator_com_nomes_diferentes_entre_specs(docs, alvo):
    a = spec_base(alvo, ident="fluxo-a")
    b = spec_base(alvo, ident="fluxo-b")
    b["actors"][1]["name"] = "Serviço de Pedidos"
    escrever_spec(docs, a)
    escrever_spec(docs, b)
    r = rodar(VALIDATE, docs)
    assert "aparece com nomes diferentes" in r.out


def test_nenhum_spec_encontrado_falha(tmp_path):
    vazio = tmp_path / "docs"
    vazio.mkdir()
    r = rodar(VALIDATE, vazio)
    assert r.code == 1
    assert "nenhum spec encontrado" in r.texto

