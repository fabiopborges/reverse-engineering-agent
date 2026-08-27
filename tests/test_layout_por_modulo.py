"""Layout por módulo — `docs/<slug>/sequence/<modulo>/specs/*.spec.json` (D1).

Decisão travada: pasta plana até ~80 specs, por módulo acima disso. Estes testes
descrevem o que já funciona hoje e o que **falha em silêncio** — que é o pior
modo de falhar num repositório cuja promessa é cobertura declarada: o spec existe,
ninguém confere, e o índice não o menciona.

Os `xfail(strict=True)` viram verde sozinhos quando a Fase 4 implementar o layout;
quando isso acontecer, o pytest acusa XPASS e obriga a remover o marcador.
"""
from __future__ import annotations

import json
import pathlib

import pytest

from conftest import CHECK_DOCS, INDEX, VALIDATE, escrever_doc, rodar, spec_base


def _spec_em_modulo(docs: pathlib.Path, alvo, modulo: str = "faturamento") -> pathlib.Path:
    spec = spec_base(alvo, ident="emissao-nota")
    destino = docs / "projeto-alvo" / "sequence" / modulo / "specs" / "emissao-nota.spec.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
    return destino


def test_validador_ja_encontra_spec_aninhado_e_deriva_o_slug(docs, alvo):
    """`rglob` + derivação do slug pelo segmento após 'docs' já funcionam."""
    _spec_em_modulo(docs, alvo)
    r = rodar(VALIDATE, docs)
    assert r.code == 0, r
    assert "### projeto: projeto-alvo" in r.out
    assert "1 spec(s) verificado(s)" in r.out


@pytest.mark.xfail(strict=True, reason="Fase 4: check_docs só olha <sequence>/specs/ e ignora "
                                       "os specs por módulo — em silêncio")
def test_check_docs_deveria_conferir_specs_por_modulo(docs, alvo):
    _spec_em_modulo(docs, alvo)
    r = rodar(CHECK_DOCS, docs)
    assert r.code == 1 and "emissao-nota" in r.out


@pytest.mark.xfail(strict=True, reason="Fase 4: index_projects usa glob fixo "
                                       "'*/sequence/specs/*.spec.json' e não vê os módulos")
def test_indice_deveria_listar_spec_por_modulo(docs, alvo):
    _spec_em_modulo(docs, alvo)
    rodar(INDEX, docs)
    assert "emissao-nota" in (docs / "projeto-alvo" / "sequence" / "README.md").read_text(encoding="utf-8")
