"""Escala — a conferência precisa continuar rodável no tamanho que motivou o plano.

A simulação da solução C# projeta 56 módulos, ~560 jornadas e ~8.400 âncoras.
Ferramenta que só fecha em projeto pequeno empurra o operador a "conferir a olho",
que é exatamente o que este repositório não aceita.

Os limites abaixo são folgados de propósito: servem para pegar regressão de ordem
de grandeza (O(n²), releitura de arquivo por âncora), não para cravar desempenho.
"""
from __future__ import annotations

import json
import time

import pytest

from conftest import INDEX, VALIDATE, VERIFY, escrever_spec, rodar, spec_base

MODULOS = 12
FLUXOS_POR_MODULO = 10
TOTAL = MODULOS * FLUXOS_POR_MODULO


@pytest.fixture
def docs_grande(docs, alvo):
    for m in range(MODULOS):
        for f in range(FLUXOS_POR_MODULO):
            spec = spec_base(alvo, ident=f"modulo-{m:02d}-fluxo-{f:02d}")
            spec["domain"] = f"modulo-{m:02d}"
            escrever_spec(docs, spec)
    return docs


@pytest.mark.slow
def test_validador_aguenta_120_specs(docs_grande):
    inicio = time.monotonic()
    r = rodar(VALIDATE, docs_grande)
    dur = time.monotonic() - inicio
    assert r.code == 0, r
    assert f"{TOTAL} spec(s) verificado(s), 0 com falha" in r.out
    assert dur < 60, f"{TOTAL} specs levaram {dur:.1f}s — investigar antes de escalar para 560"
    print(f"\nvalidate_spec: {TOTAL} specs em {dur:.2f}s")


@pytest.mark.slow
def test_verificador_de_evidencia_aguenta_600_ancoras(docs_grande):
    inicio = time.monotonic()
    r = rodar(VERIFY, docs_grande)
    dur = time.monotonic() - inicio
    assert r.code == 0, r
    ancoras = TOTAL * 6          # 5 mensagens + o source do entrypoint
    assert f"{ancoras} com âncora verificável" in r.out, r
    assert dur < 60, f"{ancoras} âncoras levaram {dur:.1f}s"
    print(f"\nverify_evidence: {ancoras} âncoras em {dur:.2f}s")


@pytest.mark.slow
def test_indice_aguenta_120_specs(docs_grande):
    inicio = time.monotonic()
    r = rodar(INDEX, docs_grande)
    dur = time.monotonic() - inicio
    assert r.code == 0, r
    assert f"1 projeto(s), {TOTAL} fluxo(s)" in r.out
    assert dur < 30, f"índice levou {dur:.1f}s"
    print(f"\nindex_projects: {TOTAL} specs em {dur:.2f}s")
