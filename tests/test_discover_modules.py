"""discover_modules.py — a parte determinística da decomposição em módulos.

Duas garantias interessam aqui, e são as duas que o resto da Fase 1 assume:

1. **A fronteira vem do que o projeto declara**, não do palpite do script. Cada módulo
   carrega `arquivo:linha` + `excerpt` copiado do manifesto — há um teste genérico que
   confronta toda âncora produzida com o arquivo real.
2. **Onde não há fronteira, o script diz que não há.** Monólito por camada devolve
   `boundaryFound: false`; propor "módulo Controllers" seria dar ao pipeline uma
   decomposição que não corresponde a jornada nenhuma.
"""
from __future__ import annotations

import json
import pathlib

import pytest

from conftest import RAIZ, rodar

DISCOVER = RAIZ / ".claude" / "skills" / "flow-mapping" / "scripts" / "discover_modules.py"


def mapear(raiz: pathlib.Path, tmp_path: pathlib.Path) -> dict:
    destino = tmp_path / "modules.json"
    r = rodar(DISCOVER, raiz, "--json", destino)
    assert r.code == 0, r
    return json.loads(destino.read_text(encoding="utf-8"))


def escrever(base: pathlib.Path, arquivos: dict[str, str]) -> pathlib.Path:
    for rel, conteudo in arquivos.items():
        alvo = base / rel
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(conteudo, encoding="utf-8")
    return base


# ------------------------------------------------------------------ garantia nº 1

def conferir_ancoras(doc: dict) -> None:
    """Toda evidência precisa existir no arquivo, na linha citada. É a mesma regra do
    verify_evidence.py, aplicada ao mapa de módulos."""
    raiz = pathlib.Path(doc["project"]["root"])
    for mod in doc["modules"]:
        assert mod["evidence"], f"módulo {mod['id']} sem evidência"
        for ev in mod["evidence"]:
            arquivo = raiz / ev["file"]
            assert arquivo.is_file(), f"{mod['id']}: {ev['file']} não existe"
            linhas = arquivo.read_text(encoding="utf-8").splitlines()
            assert 1 <= ev["line"] <= len(linhas), f"{mod['id']}: linha {ev['line']} fora de {ev['file']}"
            assert ev["excerpt"] in linhas[ev["line"] - 1], (
                f"{mod['id']}: excerpt não bate com {ev['file']}:{ev['line']}")


# ------------------------------------------------------------------------- .NET

SLN = '''Microsoft Visual Studio Solution File, Format Version 12.00
Project("{FAE04EC0-301F-11D3-BF4B-00C04F79EFBC}") = "Billing.Api", "src\\Billing.Api\\Billing.Api.csproj", "{A1}"
EndProject
Project("{FAE04EC0-301F-11D3-BF4B-00C04F79EFBC}") = "Billing.Domain", "src\\Billing.Domain\\Billing.Domain.csproj", "{A2}"
EndProject
Project("{FAE04EC0-301F-11D3-BF4B-00C04F79EFBC}") = "Billing.Tests", "test\\Billing.Tests\\Billing.Tests.csproj", "{A3}"
EndProject
'''

CSPROJ_API = '''<Project Sdk="Microsoft.NET.Sdk.Web">
  <ItemGroup>
    <ProjectReference Include="..\\Billing.Domain\\Billing.Domain.csproj" />
  </ItemGroup>
</Project>
'''

CSPROJ_SIMPLES = '<Project Sdk="Microsoft.NET.Sdk">\n</Project>\n'


@pytest.fixture
def solucao_dotnet(tmp_path):
    return escrever(tmp_path / "solucao", {
        "Solucao.sln": SLN,
        "src/Billing.Api/Billing.Api.csproj": CSPROJ_API,
        "src/Billing.Api/Program.cs": "var app = WebApplication.Create();\n",
        "src/Billing.Domain/Billing.Domain.csproj": CSPROJ_SIMPLES,
        "test/Billing.Tests/Billing.Tests.csproj": CSPROJ_SIMPLES,
    })


def test_dotnet_extrai_projetos_da_solucao(solucao_dotnet, tmp_path):
    doc = mapear(solucao_dotnet, tmp_path)
    ids = {m["id"] for m in doc["modules"]}
    assert ids == {"billing-api", "billing-domain", "billing-tests"}
    assert all(m["kind"] == "dotnet-project" for m in doc["modules"])
    assert doc["detection"]["boundaryFound"] is True
    conferir_ancoras(doc)


def test_dotnet_project_reference_vira_dependson(solucao_dotnet, tmp_path):
    """Em .NET o grafo de dependência está escrito no manifesto — é determinístico,
    e é o que evita o tracer perseguir DI pelo repositório inteiro."""
    doc = mapear(solucao_dotnet, tmp_path)
    api = next(m for m in doc["modules"] if m["id"] == "billing-api")
    assert api["dependsOn"] == ["billing-domain"]
    dominio = next(m for m in doc["modules"] if m["id"] == "billing-domain")
    assert "dependsOn" not in dominio


def test_dotnet_marca_projeto_de_teste(solucao_dotnet, tmp_path):
    doc = mapear(solucao_dotnet, tmp_path)
    testes = next(m for m in doc["modules"] if m["id"] == "billing-tests")
    assert "teste" in (testes.get("notes") or "")


def test_dotnet_projeto_fora_da_solucao_nao_some(solucao_dotnet, tmp_path):
    """Solução incompleta é comum; um .csproj fora do .sln continua sendo módulo."""
    escrever(solucao_dotnet, {"src/Billing.Jobs/Billing.Jobs.csproj": CSPROJ_SIMPLES})
    doc = mapear(solucao_dotnet, tmp_path)
    assert "billing-jobs" in {m["id"] for m in doc["modules"]}


# ------------------------------------------------------------------ Django/Python

BASE_SETTINGS = '''DJANGO_APPS = [
    "django.contrib.admin",
]

THIRD_PARTY_APPS = [
    "rest_framework",
]

LOCAL_APPS = [
    "apps.accounts",
    "apps.billing",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS
'''


def test_django_entende_installed_apps_composto(tmp_path):
    """`INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS` é a forma mais
    comum em projeto real — foi o que o alvo Django deste repositório usava, e a
    primeira versão do detector devolveu zero módulo por causa disso."""
    alvo = escrever(tmp_path / "django", {
        "config/settings/base.py": BASE_SETTINGS,
        "apps/accounts/models.py": "class User: pass\n",
        "apps/billing/models.py": "class Invoice: pass\n",
    })
    doc = mapear(alvo, tmp_path)
    assert {m["id"] for m in doc["modules"]} == {"accounts", "billing"}
    assert all(m["kind"] == "django-app" for m in doc["modules"])
    conferir_ancoras(doc)


def test_django_ignora_app_de_terceiro(tmp_path):
    alvo = escrever(tmp_path / "django2", {
        "config/settings.py": BASE_SETTINGS,
        "apps/accounts/models.py": "x = 1\n",
        "apps/billing/models.py": "x = 1\n",
    })
    doc = mapear(alvo, tmp_path)
    ids = {m["id"] for m in doc["modules"]}
    assert "rest-framework" not in ids and "admin" not in ids


def test_pacote_python_com_manifesto_proprio(tmp_path):
    alvo = escrever(tmp_path / "py", {
        "servicos/cobranca/pyproject.toml": '[project]\nname = "cobranca"\n',
        "servicos/cobranca/__init__.py": "",
    })
    doc = mapear(alvo, tmp_path)
    assert {m["id"] for m in doc["modules"]} == {"cobranca"}
    conferir_ancoras(doc)


# ------------------------------------------------------------------------- Node

def test_workspaces_node_com_dependencia_interna(tmp_path):
    alvo = escrever(tmp_path / "mono", {
        "package.json": json.dumps({"name": "raiz", "workspaces": ["packages/*"]}),
        "packages/ui/package.json": json.dumps({"name": "ui", "dependencies": {"core": "1.0.0"}}),
        "packages/core/package.json": json.dumps({"name": "core"}),
    })
    doc = mapear(alvo, tmp_path)
    assert {m["id"] for m in doc["modules"]} == {"ui", "core"}
    ui = next(m for m in doc["modules"] if m["id"] == "ui")
    assert ui["dependsOn"] == ["core"]
    conferir_ancoras(doc)


def test_package_json_proprio_fora_de_workspace(tmp_path):
    alvo = escrever(tmp_path / "app", {
        "manage.py": "x = 1\n",
        "frontend/package.json": json.dumps({"name": "frontend"}),
    })
    doc = mapear(alvo, tmp_path)
    frontend = next(m for m in doc["modules"] if m["id"] == "frontend")
    assert frontend["confidence"] == "medium", "fora de workspace declarado, é palpite informado"


# ---------------------------------------------------------------- Maven e Gradle

def test_maven_multi_modulo(tmp_path):
    alvo = escrever(tmp_path / "maven", {
        "pom.xml": "<project>\n  <modules>\n    <module>cobranca</module>\n"
                   "    <module>catalogo</module>\n  </modules>\n</project>\n",
        "cobranca/pom.xml": "<project/>\n",
        "catalogo/pom.xml": "<project/>\n",
    })
    doc = mapear(alvo, tmp_path)
    assert {m["id"] for m in doc["modules"]} == {"cobranca", "catalogo"}
    conferir_ancoras(doc)


def test_gradle_subprojetos(tmp_path):
    alvo = escrever(tmp_path / "gradle", {
        "settings.gradle": "rootProject.name = 'loja'\ninclude ':cobranca'\ninclude ':catalogo'\n",
        "cobranca/build.gradle": "plugins { id 'java' }\n",
        "catalogo/build.gradle": "plugins { id 'java' }\n",
    })
    doc = mapear(alvo, tmp_path)
    assert {m["id"] for m in doc["modules"]} == {"cobranca", "catalogo"}
    conferir_ancoras(doc)


# ------------------------------------------------------- honestidade sem fronteira

def test_monolito_por_camada_declara_que_nao_ha_fronteira(tmp_path):
    alvo = escrever(tmp_path / "monolito", {
        "controllers/user.py": "x = 1\n",
        "services/user.py": "x = 1\n",
        "models/user.py": "x = 1\n",
        "utils/dates.py": "x = 1\n",
    })
    doc = mapear(alvo, tmp_path)
    assert doc["modules"] == []
    assert doc["detection"]["boundaryFound"] is False
    assert doc["unassigned"], "as camadas precisam aparecer — omiti-las lê como cobertura"
    assert any("por camada" in q for q in doc["openQuestions"])


def test_diretorio_de_assunto_sem_manifesto_vira_pergunta(tmp_path):
    alvo = escrever(tmp_path / "assuntos", {
        "cobranca/x.py": "x = 1\n",
        "catalogo/y.py": "y = 1\n",
        "utils/z.py": "z = 1\n",
    })
    doc = mapear(alvo, tmp_path)
    assert doc["detection"]["boundaryFound"] is False
    caminhos = {u["path"] for u in doc["unassigned"]}
    assert {"cobranca", "catalogo", "utils"} <= caminhos
    assert any("module-scout" in q for q in doc["openQuestions"])


def test_diretorio_oculto_com_codigo_nao_e_ignorado(tmp_path):
    """'.claude' é o produto inteiro deste repositório: ocultar não é motivo para sumir."""
    alvo = escrever(tmp_path / "oculto", {".claude/agents/x.md": "# agente\n", "src/a.py": "a = 1\n"})
    doc = mapear(alvo, tmp_path)
    assert ".claude" in {u["path"] for u in doc["unassigned"]}


def test_limites_da_deteccao_sempre_declarados(tmp_path):
    alvo = escrever(tmp_path / "qualquer", {"a.py": "a = 1\n"})
    doc = mapear(alvo, tmp_path)
    assert any("grafo de imports" in l for l in doc["detection"]["limitations"])
    assert any("julgamento" in l for l in doc["detection"]["limitations"])


# ------------------------------------------------------------------- validação

def test_mapa_gerado_valida_contra_o_schema(solucao_dotnet, tmp_path):
    destino = tmp_path / "modules.json"
    rodar(DISCOVER, solucao_dotnet, "--json", destino)
    r = rodar(DISCOVER, "--validar", destino)
    assert r.code == 0, r
    assert "3 módulo(s)" in r.out


def test_validador_pega_id_duplicado(solucao_dotnet, tmp_path):
    destino = tmp_path / "modules.json"
    rodar(DISCOVER, solucao_dotnet, "--json", destino)
    doc = json.loads(destino.read_text(encoding="utf-8"))
    doc["modules"][1]["id"] = doc["modules"][0]["id"]
    destino.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    r = rodar(DISCOVER, "--validar", destino)
    assert r.code == 1 and "duplicado" in r.out


def test_validador_pega_dependencia_para_modulo_inexistente(solucao_dotnet, tmp_path):
    destino = tmp_path / "modules.json"
    rodar(DISCOVER, solucao_dotnet, "--json", destino)
    doc = json.loads(destino.read_text(encoding="utf-8"))
    doc["modules"][0]["dependsOn"] = ["modulo-que-nao-existe"]
    destino.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    r = rodar(DISCOVER, "--validar", destino)
    assert r.code == 1 and "não existe no mapa" in r.out


def test_mapa_vazio_precisa_declarar_ausencia_de_fronteira(tmp_path):
    destino = tmp_path / "modules.json"
    destino.write_text(json.dumps({
        "schemaVersion": "1.0",
        "project": {"name": "x", "slug": "x", "root": "/tmp/x"},
        "detection": {"tool": "manual", "method": ["manifest"]},
        "modules": [],
    }), encoding="utf-8")
    r = rodar(DISCOVER, "--validar", destino)
    assert r.code == 1 and "boundaryFound" in r.out


def test_diretorio_com_codigo_fora_dos_modulos_e_declarado(tmp_path):
    """Achar módulos não autoriza a calar sobre o resto: `config/` e `scripts/` participam
    das jornadas. Omiti-los faria o mapa parecer completo."""
    alvo = escrever(tmp_path / "misto", {
        "config/settings.py": BASE_SETTINGS,
        "apps/accounts/models.py": "x = 1\n",
        "apps/billing/models.py": "x = 1\n",
        "scripts/deploy.sh": "echo deploy\n",
        "media/logo.png": "",
    })
    doc = mapear(alvo, tmp_path)
    fora = {u["path"] for u in doc["unassigned"]}
    assert {"config", "scripts"} <= fora
    assert "media" not in fora, "diretório sem código não é lacuna de cobertura"
    assert "apps" not in fora, "pasta que só contém módulos já está coberta"
