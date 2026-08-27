"""check_docs.py — substitui três conferências que eram feitas a olho."""
from __future__ import annotations

from conftest import CHECK_DOCS, SECOES, escrever_doc, escrever_spec, rodar, spec_base


def _projeto(docs, alvo, **kw):
    spec = spec_base(alvo)
    escrever_spec(docs, spec)
    escrever_doc(docs, spec, **kw)
    return spec


def test_doc_coerente_com_o_spec_passa(docs, alvo):
    _projeto(docs, alvo)
    r = rodar(CHECK_DOCS, docs)
    assert r.code == 0, r
    assert "[OK]" in r.out


def test_diagrama_defasado_reprova(docs, alvo):
    _projeto(docs, alvo, diagrama="sequenceDiagram\n    autonumber\n    usuario->>api: desenhado à mão")
    r = rodar(CHECK_DOCS, docs)
    assert r.code == 1
    assert "defasado em relação ao spec" in r.out


def test_fix_regrava_o_diagrama_a_partir_do_spec(docs, alvo):
    spec = _projeto(docs, alvo, diagrama="sequenceDiagram\n    autonumber\n    errado->>errado: x")
    md = docs / spec["project"]["slug"] / "sequence" / f"{spec['id']}.md"
    r = rodar(CHECK_DOCS, "--fix", docs)
    assert "regravado a partir do spec" in r.out
    assert "201 Created" in md.read_text(encoding="utf-8")
    assert rodar(CHECK_DOCS, docs).code == 0


def test_bloco_mermaid_ausente_reprova(docs, alvo):
    spec = spec_base(alvo)
    escrever_spec(docs, spec)
    md = docs / spec["project"]["slug"] / "sequence" / f"{spec['id']}.md"
    md.write_text("# sem diagrama\n\n" + "\n".join(f"## {s}" for s in SECOES), encoding="utf-8")
    r = rodar(CHECK_DOCS, docs)
    assert r.code == 1
    assert "nenhum bloco" in r.out


def test_secao_obrigatoria_ausente_reprova(docs, alvo):
    _projeto(docs, alvo, secoes=[s for s in SECOES if s != "O que não foi possível confirmar"])
    r = rodar(CHECK_DOCS, docs)
    assert r.code == 1
    assert "seção obrigatória ausente: 'O que não foi possível confirmar'" in r.out


def test_link_relativo_quebrado_reprova(docs, alvo):
    _projeto(docs, alvo, extra="Veja [o outro fluxo](outro-fluxo.md).")
    r = rodar(CHECK_DOCS, docs)
    assert r.code == 1
    assert "link quebrado: outro-fluxo.md" in r.out


def test_link_relativo_valido_passa(docs, alvo):
    spec = spec_base(alvo)
    escrever_spec(docs, spec)
    escrever_doc(docs, spec, extra=f"Fonte: [spec](specs/{spec['id']}.spec.json).")
    assert rodar(CHECK_DOCS, docs).code == 0


def test_spec_sem_documentacao_reprova(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    r = rodar(CHECK_DOCS, docs)
    assert r.code == 1
    assert "spec sem documentação" in r.out


def test_documentacao_sem_spec_reprova(docs, alvo):
    spec = spec_base(alvo)
    escrever_spec(docs, spec)
    escrever_doc(docs, spec)
    orfao = spec_base(alvo, ident="fluxo-fantasma")
    escrever_doc(docs, orfao)
    r = rodar(CHECK_DOCS, docs)
    assert r.code == 1
    assert "documentação sem spec" in r.out


def test_readme_e_analise_nao_sao_tratados_como_fluxo(docs, alvo):
    spec = spec_base(alvo)
    escrever_spec(docs, spec)
    escrever_doc(docs, spec)
    pasta = docs / spec["project"]["slug"] / "sequence"
    (pasta / "README.md").write_text("# índice\n", encoding="utf-8")
    (pasta / "ANALISE.md").write_text("# log\n", encoding="utf-8")
    assert rodar(CHECK_DOCS, docs).code == 0


def test_sem_pasta_sequence_falha_com_mensagem(tmp_path):
    vazio = tmp_path / "docs"
    vazio.mkdir()
    r = rodar(CHECK_DOCS, vazio)
    assert r.code == 1
    assert "nenhuma pasta */sequence" in r.texto
