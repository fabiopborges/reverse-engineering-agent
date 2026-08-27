"""Infraestrutura dos testes das ferramentas determinísticas.

Os testes exercitam os scripts pelo **contrato de linha de comando** (argumentos,
stdout, exit code), não pelas funções internas: é assim que o `check.sh`, o CI e o
agente os chamam. Um teste que só importa a função não pegaria uma regressão no
parsing de argumentos nem no código de saída — que é justamente o que decide se
uma análise "passou".
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
SPEC_SCRIPTS = RAIZ / ".claude" / "skills" / "spec-json" / "scripts"
SEC_SCRIPTS = RAIZ / ".claude" / "skills" / "security-posture" / "scripts"

VALIDATE = SPEC_SCRIPTS / "validate_spec.py"
VERIFY = SPEC_SCRIPTS / "verify_evidence.py"
CHECK_DOCS = SPEC_SCRIPTS / "check_docs.py"
DIAGRAM = SPEC_SCRIPTS / "spec_to_diagram.py"
INDEX = SPEC_SCRIPTS / "index_projects.py"

GOLDEN = pathlib.Path(__file__).resolve().parent / "fixtures" / "golden"


# --------------------------------------------------------------------- execução

class Saida:
    """Resultado de um script: exit code + texto, com asserts legíveis."""

    def __init__(self, proc: subprocess.CompletedProcess):
        self.code = proc.returncode
        self.out = proc.stdout
        self.err = proc.stderr
        self.texto = proc.stdout + proc.stderr

    def __repr__(self) -> str:  # aparece quando o assert falha
        return f"<exit={self.code}>\n{self.texto}"

    def contem(self, *trechos: str) -> bool:
        return all(t in self.texto for t in trechos)


def rodar(script: pathlib.Path, *args, env: dict[str, str] | None = None) -> Saida:
    ambiente = None
    if env:
        import os
        ambiente = {**os.environ, **env}
    proc = subprocess.run(
        [sys.executable, str(script), *[str(a) for a in args]],
        capture_output=True, text=True, cwd=str(RAIZ), env=ambiente,
    )
    return Saida(proc)


def render(spec: dict, fmt: str = "mermaid") -> str:
    """Reusa o gerador oficial — o mesmo que o check_docs usa."""
    espec = importlib.util.spec_from_file_location("spec_to_diagram", DIAGRAM)
    mod = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(mod)
    return mod.render(spec, fmt)


# --------------------------------------------------------- projeto-alvo simulado

FONTE = {
    "app/views.py": '''"""Views da aplicação exemplo."""
from http import JsonResponse


@route("/pedidos")
def criar_pedido(request):
    # valida a entrada antes de tocar no banco
    dados = validar(request.body)
    pedido = salvar(dados)
    return JsonResponse({"id": pedido.id}, status=201)
''',
    "app/repo.py": '''def salvar(pedido):
    return db.execute("INSERT INTO pedidos (dados) VALUES (?)", pedido)
''',
}


def _escrever_fonte(raiz: pathlib.Path) -> None:
    for rel, conteudo in FONTE.items():
        alvo = raiz / rel
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(conteudo, encoding="utf-8")


@pytest.fixture
def alvo(tmp_path: pathlib.Path) -> pathlib.Path:
    """Projeto analisado, sem git. Sem HEAD, o verificador não pode dizer
    'DEFASADO' — âncora que não casa aqui é 'ERRADO'."""
    raiz = tmp_path / "alvo"
    _escrever_fonte(raiz)
    return raiz


@pytest.fixture
def alvo_git(tmp_path: pathlib.Path):
    """Projeto analisado com git — permite distinguir DEFASADO de ERRADO."""
    raiz = tmp_path / "alvo-git"
    _escrever_fonte(raiz)
    git = ["git", "-c", "user.email=teste@exemplo", "-c", "user.name=teste", "-C", str(raiz)]
    subprocess.run([*git[:1], "-C", str(raiz), "init", "-q"], check=True, capture_output=True)
    subprocess.run([*git, "add", "-A"], check=True, capture_output=True)
    subprocess.run([*git, "commit", "-qm", "inicial"], check=True, capture_output=True)
    head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    return raiz, head


# ------------------------------------------------------------------ specs base

def spec_base(root: pathlib.Path | None, *, ident: str = "criacao-pedido",
              slug: str = "projeto-alvo", versao: str = "1.1") -> dict:
    """Spec mínimo e **válido**: 3 atores, 5 passos, evidência com excerpt que
    casa com a fixture FONTE. Cada teste degrada uma coisa de cada vez a partir
    daqui — assim a falha aponta para a regra, não para o fixture."""
    projeto = {"name": "Projeto Alvo", "slug": slug, "languages": ["python"]}
    if root is not None:
        projeto["root"] = str(root)
    return {
        "specVersion": versao,
        "id": ident,
        "project": projeto,
        "title": "Criação de pedido",
        "description": "O usuário envia um pedido e a API o grava no banco.",
        "domain": "pedidos",
        "criticality": "high",
        "trigger": "usuário submete o formulário de pedido",
        "entrypoint": {
            "kind": "http",
            "reference": "POST /pedidos",
            "source": {"file": "app/views.py", "line": 5, "excerpt": '@route("/pedidos")'},
        },
        "actors": [
            {"id": "usuario", "name": "Usuário", "type": "user"},
            {"id": "api", "name": "API de Pedidos", "type": "service"},
            {"id": "banco", "name": "Banco de dados", "type": "database"},
        ],
        "messages": [
            {"from": "usuario", "to": "api", "label": "POST /pedidos", "type": "synchronous",
             "source": {"file": "app/views.py", "line": 5, "excerpt": '@route("/pedidos")'}},
            {"from": "api", "to": "api", "label": "valida a entrada", "type": "self",
             "source": {"file": "app/views.py", "line": 8, "excerpt": "dados = validar(request.body)"}},
            {"from": "api", "to": "banco", "label": "INSERT pedidos", "type": "synchronous",
             "source": {"file": "app/repo.py", "line": 2, "excerpt": "return db.execute("}},
            {"from": "banco", "to": "api", "label": "id do pedido", "type": "return",
             "source": {"file": "app/repo.py", "line": 2, "excerpt": "return db.execute("}},
            {"from": "api", "to": "usuario", "label": "201 Created", "type": "return",
             "source": {"file": "app/views.py", "line": 10, "excerpt": "return JsonResponse("}},
        ],
        "provenance": {
            "analyzedAt": "2026-08-26",
            "method": ["grep-heuristic"],
            "confidence": "high",
            "filesExamined": ["app/views.py", "app/repo.py"],
        },
    }


def escrever_spec(docs: pathlib.Path, spec: dict, *, slug: str | None = None,
                  ident: str | None = None) -> pathlib.Path:
    slug = slug or spec["project"]["slug"]
    ident = ident or spec["id"]
    destino = docs / slug / "sequence" / "specs" / f"{ident}.spec.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return destino


SECOES = ["O que é?", "Passo a passo", "Diagrama", "Quando algo dá errado",
          "Onde isso está no código", "O que não foi possível confirmar"]


def escrever_doc(docs: pathlib.Path, spec: dict, *, diagrama: str | None = None,
                 secoes: list[str] | None = None, extra: str = "") -> pathlib.Path:
    """Markdown do fluxo, com o diagrama gerado pelo script — nunca escrito à mão."""
    corpo = [f"# {spec['title']}", ""]
    for sec in (secoes if secoes is not None else SECOES):
        corpo += [f"## {sec}", ""]
        if sec == "Diagrama":
            corpo += ["```mermaid", diagrama if diagrama is not None else render(spec), "```", ""]
        else:
            corpo += ["texto.", ""]
    corpo.append(extra)
    destino = docs / spec["project"]["slug"] / "sequence" / f"{spec['id']}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("\n".join(corpo), encoding="utf-8")
    return destino


@pytest.fixture
def docs(tmp_path: pathlib.Path) -> pathlib.Path:
    """Árvore docs/ isolada — os scripts derivam o slug do projeto do caminho,
    então o diretório precisa mesmo se chamar 'docs'."""
    d = tmp_path / "docs"
    d.mkdir()
    return d
