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


# ------------------------------------------------------- módulo (specVersion 1.2)

def escrever_mapa(docs, *ids, slug="projeto-alvo"):
    (docs / slug).mkdir(parents=True, exist_ok=True)
    (docs / slug / "modules.json").write_text(json.dumps({
        "schemaVersion": "1.0",
        "project": {"name": "Projeto Alvo", "slug": slug, "root": "/tmp/alvo"},
        "detection": {"tool": "teste", "method": ["manifest"], "boundaryFound": True},
        "modules": [{"id": i, "name": i.title(), "paths": [i], "kind": "django-app",
                     "confidence": "high",
                     "evidence": [{"file": "settings.py", "line": 1, "excerpt": i}]} for i in ids],
    }, ensure_ascii=False), encoding="utf-8")


def test_1_2_exige_modulo(docs, alvo):
    spec = spec_base(alvo, versao="1.2")
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "specVersion 1.2 exige 'module'" in r.out


def test_1_2_com_modulo_valido_passa(docs, alvo):
    escrever_mapa(docs, "pedidos")
    spec = spec_base(alvo, versao="1.2")
    spec["module"] = {"id": "pedidos", "name": "Pedidos"}
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 0, r


def test_modulo_inexistente_no_mapa_e_erro(docs, alvo):
    """Apontar para módulo que não existe manda quem lê procurar no lugar errado —
    é o mesmo dano de uma âncora errada."""
    escrever_mapa(docs, "pedidos")
    spec = spec_base(alvo, versao="1.2")
    spec["module"] = {"id": "faturamento", "name": "Faturamento"}
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "não existe no modules.json" in r.out


def test_spec_antigo_sem_modulo_em_projeto_com_mapa_e_aviso(docs, alvo):
    escrever_mapa(docs, "pedidos")
    escrever_spec(docs, spec_base(alvo))          # 1.1, sem module
    r = rodar(VALIDATE, docs)
    assert r.code == 0
    assert "não conta para a cobertura de nenhum módulo" in r.out
    assert rodar(VALIDATE, docs, "--strict").code == 1


def test_crosses_modules_precisa_existir_e_nao_repetir_o_dono(docs, alvo):
    escrever_mapa(docs, "pedidos", "estoque")
    spec = spec_base(alvo, versao="1.2")
    spec["module"] = {"id": "pedidos", "name": "Pedidos"}
    spec["crossesModules"] = ["estoque", "pedidos", "fantasma"]
    escrever_spec(docs, spec)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "crossesModules cita 'fantasma'" in r.out
    assert "repete o módulo dono da jornada" in r.out


def test_mesmo_ponto_de_entrada_em_dois_modulos_e_erro(docs, alvo):
    """O erro clássico de dividir a análise por módulo: a mesma jornada rastreada duas
    vezes, uma de cada lado da fronteira."""
    escrever_mapa(docs, "pedidos", "estoque")
    a = spec_base(alvo, ident="fluxo-a", versao="1.2")
    a["module"] = {"id": "pedidos", "name": "Pedidos"}
    b = spec_base(alvo, ident="fluxo-b", versao="1.2")
    b["module"] = {"id": "estoque", "name": "Estoque"}
    escrever_spec(docs, a)
    escrever_spec(docs, b)
    r = rodar(VALIDATE, docs)
    assert r.code == 1
    assert "é ponto de entrada de 2 specs" in r.out
    assert "pertence ao módulo do seu ponto de entrada" in r.out


def test_mesmo_ponto_de_entrada_no_mesmo_modulo_e_so_aviso(docs, alvo):
    escrever_mapa(docs, "pedidos")
    for ident in ("fluxo-a", "fluxo-b"):
        s = spec_base(alvo, ident=ident, versao="1.2")
        s["module"] = {"id": "pedidos", "name": "Pedidos"}
        escrever_spec(docs, s)
    r = rodar(VALIDATE, docs)
    assert "é ponto de entrada de 2 specs" in r.out
    assert r.code == 0, "no mesmo módulo pode ser divisão legítima de uma jornada grande"
