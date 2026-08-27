"""index_projects.py — índices gerados, nunca escritos à mão.

O contrato tem duas metades: o bloco entre marcadores é da máquina; tudo fora dele
é do humano e não pode ser perdido numa regeneração.
"""
from __future__ import annotations

from conftest import INDEX, escrever_spec, rodar, spec_base


def test_gera_indice_do_projeto_e_catalogo(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    r = rodar(INDEX, docs)
    assert r.code == 0, r
    indice = (docs / "projeto-alvo" / "sequence" / "README.md").read_text(encoding="utf-8")
    catalogo = (docs / "README.md").read_text(encoding="utf-8")
    assert "`criacao-pedido`" in indice
    assert "Criação de pedido" in indice
    assert "pedidos" in indice and "alta" in indice          # domínio e criticidade traduzidos
    assert "projeto-alvo" in catalogo and "python" in catalogo


def test_check_falha_quando_defasado_e_nao_escreve(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    r = rodar(INDEX, "--check", docs)
    assert r.code == 1
    assert "[DEFASADO]" in r.out
    assert not (docs / "README.md").exists(), "--check não pode escrever"


def test_check_passa_depois_de_gerar(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    rodar(INDEX, docs)
    assert rodar(INDEX, "--check", docs).code == 0


def test_regeneracao_e_idempotente(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    rodar(INDEX, docs)
    antes = (docs / "README.md").read_text(encoding="utf-8")
    r = rodar(INDEX, docs)
    assert (docs / "README.md").read_text(encoding="utf-8") == antes
    assert "[atualizado]" not in r.out


def test_texto_escrito_a_mao_fora_dos_marcadores_sobrevive(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    rodar(INDEX, docs)
    indice = docs / "projeto-alvo" / "sequence" / "README.md"
    texto = indice.read_text(encoding="utf-8")
    indice.write_text(texto.replace("<!-- BEGIN:auto-index -->",
                                    "Contexto do projeto e priorização adotada.\n\n<!-- BEGIN:auto-index -->"),
                      encoding="utf-8")
    escrever_spec(docs, spec_base(alvo, ident="segundo-fluxo"))
    rodar(INDEX, docs)
    novo = indice.read_text(encoding="utf-8")
    assert "Contexto do projeto e priorização adotada." in novo
    assert "`segundo-fluxo`" in novo


def test_dois_projetos_aparecem_no_catalogo(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    outro = spec_base(alvo, slug="outro-projeto", ident="fluxo-b")
    outro["project"]["name"] = "Outro Projeto"
    escrever_spec(docs, outro)
    rodar(INDEX, docs)
    catalogo = (docs / "README.md").read_text(encoding="utf-8")
    assert "projeto-alvo" in catalogo and "outro-projeto" in catalogo
    assert "2 projeto(s), 2 fluxo(s)" in rodar(INDEX, docs).out


def test_sem_spec_nenhum_falha(tmp_path):
    vazio = tmp_path / "docs"
    vazio.mkdir()
    r = rodar(INDEX, vazio)
    assert r.code == 1
    assert "nenhum spec" in r.texto
