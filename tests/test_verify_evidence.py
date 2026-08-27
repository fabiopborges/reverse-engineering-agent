"""verify_evidence.py — o script que torna 'evidência acima de plausibilidade'
verificável em vez de aspiracional.

Os quatro vereditos (OK · DESLOCADO · DEFASADO · ERRADO) são o coração do agente:
cada um leva a uma ação diferente de quem recebe a análise. Testar o veredito errado
seria pior que não testar — por isso cada situação tem seu caso.
"""
from __future__ import annotations

import json

from conftest import VERIFY, escrever_spec, rodar, spec_base


def test_ancora_que_casa_e_ok(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    r = rodar(VERIFY, docs)
    assert r.code == 0, r
    assert "[OK]" in r.out
    assert "OK" in r.out and "0 com falha" in r.out


def test_ancora_em_outra_linha_e_deslocado(docs, alvo):
    spec = spec_base(alvo)
    spec["messages"][1]["source"]["line"] = 6      # o excerpt está mesmo na 8
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert "DESLOCADO" in r.out
    assert "a âncora está na linha 8" in r.out
    assert r.code == 0, "deslocamento é corrigível, não reprova"
    assert rodar(VERIFY, docs, "--strict").code == 1


def test_fix_lines_corrige_a_linha_no_arquivo(docs, alvo):
    spec = spec_base(alvo)
    spec["messages"][1]["source"]["line"] = 6
    destino = escrever_spec(docs, spec)
    r = rodar(VERIFY, "--fix-lines", docs)
    assert "linha 6 -> 8 (corrigido)" in r.out, r
    gravado = json.loads(destino.read_text(encoding="utf-8"))
    assert gravado["messages"][1]["source"]["line"] == 8
    assert rodar(VERIFY, docs).contem("[OK]")


def test_ancora_sumida_com_commit_diferente_e_defasado(docs, alvo_git):
    raiz, _head = alvo_git
    spec = spec_base(raiz)
    spec["provenance"]["commit"] = "0" * 40        # análise feita em outro commit
    spec["messages"][2]["source"]["excerpt"] = "linha que não existe mais"
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert "DEFASADO" in r.out, r
    assert r.code == 0, "código mudou desde a análise: fila do /re-refresh, não erro"
    assert rodar(VERIFY, "--strict", docs).code == 1


def test_ancora_sumida_com_mesmo_commit_e_errado(docs, alvo_git):
    raiz, head = alvo_git
    spec = spec_base(raiz)
    spec["provenance"]["commit"] = head
    spec["messages"][2]["source"]["excerpt"] = "citação que nunca existiu"
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert "ERRADO" in r.out and "nasceu errada" in r.out
    assert r.code == 1, "referência errada reprova — é o defeito que o agente existe para evitar"


def test_arquivo_inexistente_no_alvo_e_errado(docs, alvo):
    spec = spec_base(alvo)
    spec["messages"][0]["source"]["file"] = "app/nao_existe.py"
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert r.code == 1
    assert "arquivo não existe no alvo" in r.out


def test_linha_fora_do_arquivo_e_errado(docs, alvo):
    spec = spec_base(alvo)
    spec["messages"][2]["source"]["line"] = 900
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert r.code == 1
    assert "fora de app/repo.py" in r.out


def test_linha_em_branco_nao_e_evidencia(docs, alvo):
    spec = spec_base(alvo, versao="1.0")
    spec["messages"][0]["source"] = {"file": "app/views.py", "line": 3}
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert r.code == 1
    assert "é linha em branco" in r.out


def test_linha_so_comentario_e_aviso(docs, alvo):
    spec = spec_base(alvo, versao="1.0")
    spec["messages"][0]["source"] = {"file": "app/views.py", "line": 7}
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert "é só comentário" in r.out
    assert r.code == 0


def test_decorador_e_boa_evidencia(docs, alvo):
    """'@route(...)' começa com '@': é decorador, não comentário — e costuma ser
    a melhor evidência de um ponto de entrada."""
    escrever_spec(docs, spec_base(alvo))
    r = rodar(VERIFY, docs)
    assert "comentário" not in r.out


def test_sem_excerpt_conta_como_sem_ancora(docs, alvo):
    spec = spec_base(alvo, versao="1.0")
    for m in spec["messages"]:
        m["source"].pop("excerpt", None)
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert "SEM_ANCORA" in r.out
    assert "5 sem âncora" in r.out


def test_alvo_ausente_da_maquina_e_pulado_com_motivo(docs, tmp_path):
    spec = spec_base(tmp_path / "alvo-que-nao-existe")
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert "PULADO" in r.out
    assert "não está nesta máquina" in r.out
    assert r.code == 0, "não fingir que verificou é o comportamento certo"


def test_root_ausente_no_spec_e_pulado(docs):
    spec = spec_base(None)
    escrever_spec(docs, spec)
    r = rodar(VERIFY, docs)
    assert "project.root ausente" in r.out


def test_segredo_transcrito_na_documentacao_reprova(docs, alvo):
    escrever_spec(docs, spec_base(alvo))
    chave = "AKIA" + "QWERTYUIOPASDFGH"          # padrão sintético, montado em partes
    (docs / "projeto-alvo" / "sequence" / "notas.md").write_text(
        f"config observada: aws_access_key_id = {chave}\n", encoding="utf-8")
    r = rodar(VERIFY, docs)
    assert r.code == 1
    assert "possível chave AWS transcrito na documentação" in r.out
    assert rodar(VERIFY, "--no-secrets", docs).code == 0


def test_findings_de_seguranca_tambem_sao_verificados(docs, alvo):
    """Achado de segurança sem âncora verificável é tão inútil quanto passo de
    fluxo sem ela — o mesmo verificador cobre os dois contratos."""
    findings = {
        "project": {"name": "Projeto Alvo", "slug": "projeto-alvo", "root": str(alvo)},
        "findings": [{
            "id": "SQL-001",
            "title": "Concatenação em consulta",
            "evidence": [{"file": "app/repo.py", "line": 2, "excerpt": "citação inventada"}],
        }],
    }
    destino = docs / "projeto-alvo" / "security"
    destino.mkdir(parents=True)
    (destino / "findings.json").write_text(json.dumps(findings, ensure_ascii=False), encoding="utf-8")
    r = rodar(VERIFY, docs)
    assert r.code == 1
    assert "findings.json" in r.out and "ERRADO" in r.out


def test_mapa_de_modulos_tambem_e_verificado(docs, alvo, tmp_path):
    """A fronteira de módulo é afirmação como qualquer outra: se a âncora não bate com
    o manifesto, ela não vale mais que um palpite bem formatado."""
    mapa = {
        "schemaVersion": "1.0",
        "project": {"name": "Projeto Alvo", "slug": "projeto-alvo", "root": str(alvo)},
        "detection": {"tool": "manual", "method": ["manifest"], "boundaryFound": True},
        "modules": [{
            "id": "pedidos", "name": "Pedidos", "paths": ["app"], "kind": "django-app",
            "confidence": "high",
            "evidence": [{"file": "app/views.py", "line": 5, "excerpt": "linha inventada"}],
        }],
    }
    (docs / "projeto-alvo").mkdir(parents=True, exist_ok=True)
    (docs / "projeto-alvo" / "modules.json").write_text(json.dumps(mapa, ensure_ascii=False), encoding="utf-8")
    r = rodar(VERIFY, docs)
    assert r.code == 1
    assert "modules.json" in r.out and "ERRADO" in r.out
