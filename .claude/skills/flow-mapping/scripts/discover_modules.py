#!/usr/bin/env python3
"""Descobre os módulos do projeto analisado — a parte determinística da Fase 1.5.

Divisão de trabalho do repositório: **a máquina propõe fronteiras a partir do que está
escrito nos manifestos**; o agente (`module-scout`) confirma abrindo os arquivos, nomeia
no vocabulário do negócio e atribui criticidade. Nada aqui adivinha o nome de negócio de
um módulo, e nada aqui inventa fronteira onde o projeto não declara uma.

Ecossistemas reconhecidos:
    .NET        .sln + .csproj/.fsproj/.vbproj (ProjectReference vira dependsOn)
    Maven       <module> em pom.xml, recursivo
    Gradle      include ':a:b' em settings.gradle(.kts)
    Node        workspaces em package.json, pnpm-workspace.yaml, lerna.json
    Django      INSTALLED_APPS que resolvem para diretório local
    Python      subdiretórios com pyproject.toml / setup.py
    Go          go.mod + cmd/* e pacotes de topo
    Compose     serviços com build.context em docker-compose.y*ml

Quando **nenhuma** dessas fronteiras existe (monólito organizado por camada), o script diz
`boundaryFound: false` e lista as camadas em `unassigned`. Propor "módulo Controllers,
módulo Services" seria pior que não propor nada: daria ao resto do pipeline uma
decomposição que não corresponde a nenhuma jornada de negócio.

Uso:
    python3 discover_modules.py <raiz>                    # tabela legível
    python3 discover_modules.py <raiz> --json modules.json
    python3 discover_modules.py --validar modules.json    # confere contra o schema
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
import unicodedata

VERSAO = "1.0"
AQUI = pathlib.Path(__file__).resolve().parent
SCHEMA = AQUI.parent / "schema" / "modules.schema.json"
REPO_ROOT = AQUI.parents[4]

IGNORAR = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", "__pycache__",
    "dist", "build", "target", "out", "bin", "obj", "vendor",
    # 'packages/' NÃO entra: é o nome padrão de workspace em monorepo JS (packages/*).
    # Ignorá-lo — como a primeira versão fazia — apagava o layout mais comum de todos.
    ".idea", ".vs", ".vscode", ".terraform", ".next", ".nuxt", "coverage",
    ".github", ".circleci", ".husky", ".gitlab",
    "site-packages", ".pytest_cache", ".mypy_cache", ".gradle", ".tox",
}

# Nomes que denotam CAMADA, não módulo. Um diretório chamado 'services' agrupa por
# tipo técnico; um chamado 'billing' agrupa por assunto. Só o segundo é um módulo.
NOMES_DE_CAMADA = {
    "controllers", "controller", "services", "service", "models", "model", "views", "view",
    "repositories", "repository", "repositories", "dao", "daos", "dtos", "dto", "entities",
    "entity", "handlers", "handler", "middleware", "middlewares", "utils", "util", "helpers",
    "helper", "common", "commons", "shared", "core", "lib", "libs", "config", "configs",
    "interfaces", "contracts", "mappers", "validators", "exceptions", "constants", "types",
    "migrations", "static", "templates", "assets", "public", "resources", "scripts", "docs",
    "test", "tests", "spec", "specs", "fixtures", "mocks", "infra", "infrastructure",
    "api", "app", "src", "main", "internal", "pkg", "cmd", "web", "ui", "components", "hooks",
}


# --------------------------------------------------------------------- utilidades

_cache: dict[pathlib.Path, list[str]] = {}


def linhas(arquivo: pathlib.Path) -> list[str]:
    if arquivo not in _cache:
        try:
            _cache[arquivo] = arquivo.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            _cache[arquivo] = []
    return _cache[arquivo]


def kebab(texto: str) -> str:
    """'Billing.Api' -> 'billing-api'; 'apps.evaluations' -> 'apps-evaluations'."""
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    t = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", t)
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    t = re.sub(r"-{2,}", "-", t)
    return t or "modulo"


def rel(caminho: pathlib.Path, raiz: pathlib.Path) -> str:
    try:
        return caminho.resolve().relative_to(raiz.resolve()).as_posix()
    except ValueError:
        return caminho.as_posix()


def evidencia(arquivo: pathlib.Path, raiz: pathlib.Path, agulha: str,
              derivado: str = "manifest") -> dict | None:
    """Âncora **copiada do arquivo**, nunca digitada — a regra que mais custou caro aqui.

    Procura a primeira linha que contém `agulha` e devolve o texto exato dela.
    """
    for n, linha in enumerate(linhas(arquivo), 1):
        if agulha in linha:
            return {"file": rel(arquivo, raiz), "line": n,
                    "excerpt": linha.strip()[:300], "derivedFrom": derivado}
    if linhas(arquivo):
        return {"file": rel(arquivo, raiz), "line": 1,
                "excerpt": linhas(arquivo)[0].strip()[:300], "derivedFrom": derivado}
    return None


def caminhar(raiz: pathlib.Path, padrao: str):
    """glob recursivo que não entra em diretório ignorado."""
    for p in raiz.rglob(padrao):
        if not any(parte in IGNORAR for parte in p.parts):
            yield p


def subdiretorios(base: pathlib.Path) -> list[pathlib.Path]:
    if not base.is_dir():
        return []
    # Diretório oculto NÃO é ignorado por ser oculto: '.claude' pode ser o produto inteiro.
    # Só sai o que está em IGNORAR — ferramenta e build, não código de aplicação.
    return sorted(d for d in base.iterdir() if d.is_dir() and d.name not in IGNORAR)


class Modulo:
    def __init__(self, ident, name, paths, kind, evidence, confidence="high",
                 depends_on=None, notes=None):
        self.id = ident
        self.name = name
        self.paths = paths
        self.kind = kind
        self.evidence = [e for e in evidence if e]
        self.depends_on = depends_on or []
        self.confidence = confidence
        self.notes = notes

    def dict(self) -> dict:
        d = {"id": self.id, "name": self.name, "paths": self.paths, "kind": self.kind,
             "evidence": self.evidence, "confidence": self.confidence}
        if self.depends_on:
            d["dependsOn"] = sorted(set(self.depends_on))
        if self.notes:
            d["notes"] = self.notes
        return d


# ----------------------------------------------------------------------- .NET

RX_SLN = re.compile(r'^Project\("\{[^}]+\}"\)\s*=\s*"([^"]+)",\s*"([^"]+)"', re.M)
RX_PROJREF = re.compile(r'ProjectReference\s+Include\s*=\s*"([^"]+)"', re.I)


def detectar_dotnet(raiz: pathlib.Path) -> list[Modulo]:
    slns = sorted(caminhar(raiz, "*.sln"))
    projetos: dict[pathlib.Path, tuple[str, pathlib.Path]] = {}   # csproj -> (nome, sln)
    for sln in slns:
        texto = "\n".join(linhas(sln))
        for nome, caminho_win in RX_SLN.findall(texto):
            caminho = sln.parent / caminho_win.replace("\\", "/")
            if caminho.suffix.lower() in (".csproj", ".fsproj", ".vbproj"):
                projetos[caminho.resolve()] = (nome, sln)

    # Projeto fora de qualquer .sln continua sendo módulo — solução incompleta é comum.
    for ext in ("*.csproj", "*.fsproj", "*.vbproj"):
        for proj in caminhar(raiz, ext):
            projetos.setdefault(proj.resolve(), (proj.stem, proj))

    por_id: dict[pathlib.Path, str] = {p: kebab(nome) for p, (nome, _) in projetos.items()}
    modulos = []
    for proj, (nome, origem) in sorted(projetos.items()):
        if not proj.exists():
            continue
        deps = []
        for ref in RX_PROJREF.findall("\n".join(linhas(proj))):
            alvo = (proj.parent / ref.replace("\\", "/")).resolve()
            if alvo in por_id:
                deps.append(por_id[alvo])
        ev = [evidencia(origem, raiz, nome if origem.suffix == ".sln" else "<Project")]
        if origem.suffix == ".sln":
            ev.append(evidencia(proj, raiz, "<Project"))
        teste = bool(re.search(r"\.(tests?|specs?)$", nome, re.I))
        modulos.append(Modulo(
            por_id[proj], nome, [rel(proj.parent, raiz)], "dotnet-project", ev,
            depends_on=deps,
            notes="projeto de teste — sem jornada própria" if teste else None,
        ))
    return modulos


# ---------------------------------------------------------------------- Maven

def detectar_maven(raiz: pathlib.Path) -> list[Modulo]:
    modulos: list[Modulo] = []
    vistos: set[pathlib.Path] = set()
    for pom in sorted(caminhar(raiz, "pom.xml")):
        for n, linha in enumerate(linhas(pom), 1):
            m = re.search(r"<module>([^<]+)</module>", linha)
            if not m:
                continue
            destino = (pom.parent / m.group(1).strip()).resolve()
            if destino in vistos or not destino.is_dir():
                continue
            vistos.add(destino)
            modulos.append(Modulo(
                kebab(destino.name), destino.name, [rel(destino, raiz)], "maven-module",
                [{"file": rel(pom, raiz), "line": n, "excerpt": linha.strip()[:300],
                  "derivedFrom": "manifest"}]))
    return modulos


# --------------------------------------------------------------------- Gradle

RX_GRADLE = re.compile(r"""include\s*\(?\s*['"]:?([A-Za-z0-9_.:\-]+)['"]""")


def detectar_gradle(raiz: pathlib.Path) -> list[Modulo]:
    modulos: list[Modulo] = []
    for nome_arq in ("settings.gradle", "settings.gradle.kts"):
        for settings in sorted(caminhar(raiz, nome_arq)):
            for n, linha in enumerate(linhas(settings), 1):
                for alvo in RX_GRADLE.findall(linha):
                    destino = settings.parent / alvo.replace(":", "/")
                    if not destino.is_dir():
                        continue
                    modulos.append(Modulo(
                        kebab(alvo.replace(":", "-")), alvo, [rel(destino, raiz)],
                        "gradle-subproject",
                        [{"file": rel(settings, raiz), "line": n, "excerpt": linha.strip()[:300],
                          "derivedFrom": "manifest"}]))
    return modulos


# ----------------------------------------------------------------------- Node

def _pacotes_de_globs(base: pathlib.Path, globs: list[str]) -> list[pathlib.Path]:
    achados: list[pathlib.Path] = []
    for g in globs:
        for destino in sorted(base.glob(g)):
            if destino.is_dir() and (destino / "package.json").is_file() \
                    and not any(p in IGNORAR for p in destino.parts):
                achados.append(destino)
    return achados


def detectar_node(raiz: pathlib.Path) -> list[Modulo]:
    modulos: list[Modulo] = []
    origens: list[tuple[pathlib.Path, list[str], str]] = []

    pkg = raiz / "package.json"
    if pkg.is_file():
        try:
            dados = json.loads(pkg.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            dados = {}
        ws = dados.get("workspaces")
        globs = ws.get("packages", []) if isinstance(ws, dict) else (ws or [])
        if globs:
            origens.append((pkg, list(globs), "workspaces"))

    pnpm = raiz / "pnpm-workspace.yaml"
    if pnpm.is_file():   # YAML lido por regex: sem dependência extra, e declarado como heurística
        globs = [m.group(1) for l in linhas(pnpm) if (m := re.match(r"\s*-\s*['\"]?([^'\"\n]+)", l))]
        if globs:
            origens.append((pnpm, globs, "packages:"))

    lerna = raiz / "lerna.json"
    if lerna.is_file():
        try:
            globs = json.loads(lerna.read_text(encoding="utf-8")).get("packages", [])
        except (OSError, json.JSONDecodeError):
            globs = []
        if globs:
            origens.append((lerna, list(globs), "packages"))

    nomes: dict[str, str] = {}
    encontrados: list[tuple[pathlib.Path, pathlib.Path, str, dict]] = []
    for origem, globs, agulha in origens:
        for destino in _pacotes_de_globs(raiz, globs):
            try:
                meta = json.loads((destino / "package.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                meta = {}
            nome = meta.get("name") or destino.name
            nomes[nome] = kebab(nome)
            encontrados.append((origem, destino, nome, meta))

    for origem, destino, nome, meta in encontrados:
        deps = [nomes[d] for chave in ("dependencies", "devDependencies", "peerDependencies")
                for d in (meta.get(chave) or {}) if d in nomes and nomes[d] != kebab(nome)]
        modulos.append(Modulo(
            kebab(nome), nome, [rel(destino, raiz)], "workspace-package",
            [evidencia(origem, raiz, agulha), evidencia(destino / "package.json", raiz, '"name"')],
            depends_on=deps))
    return modulos


# --------------------------------------------------------------------- Django

def detectar_django(raiz: pathlib.Path) -> list[Modulo]:
    """Aceita `INSTALLED_APPS` literal **e** a forma composta que a maioria dos projetos usa
    (`INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS`): varre toda lista
    `*_APPS` e fica com as entradas que resolvem para um diretório do próprio projeto."""
    modulos: list[Modulo] = []
    vistos: set[str] = set()
    candidatos = list(caminhar(raiz, "settings.py")) + list(caminhar(raiz, "settings/*.py"))
    for settings in sorted(set(candidatos)):
        conteudo = linhas(settings)
        dentro = False
        for n, linha in enumerate(conteudo, 1):
            if re.match(r"\s*[A-Z_]*APPS\s*=\s*\[", linha):
                dentro = True
                continue
            if dentro and "]" in linha:
                dentro = False
                continue
            if not dentro:
                continue
            m = re.search(r"['\"]([A-Za-z0-9_.]+)['\"]", linha)
            if not m:
                continue
            dotted = m.group(1)
            if dotted.startswith("django.") or dotted in vistos:
                continue
            destino = raiz / dotted.replace(".", "/")
            if not destino.is_dir():                       # app de terceiro, não do projeto
                continue
            vistos.add(dotted)
            modulos.append(Modulo(
                kebab(dotted.split(".")[-1]), dotted, [rel(destino, raiz)], "django-app",
                [{"file": rel(settings, raiz), "line": n, "excerpt": linha.strip()[:300],
                  "derivedFrom": "manifest"}]))
    return modulos


def detectar_node_subprojeto(raiz: pathlib.Path) -> list[Modulo]:
    """package.json próprio fora de workspace declarado — o caso do `frontend/` ao lado
    de um backend. Confiança média: pode ser módulo de verdade ou ferramenta de build."""
    modulos: list[Modulo] = []
    for destino in subdiretorios(raiz):
        pkg = destino / "package.json"
        if not pkg.is_file():
            continue
        try:
            meta = json.loads(pkg.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = {}
        nome = meta.get("name") or destino.name
        modulos.append(Modulo(
            kebab(nome), nome, [rel(destino, raiz)], "workspace-package",
            [evidencia(pkg, raiz, '"name"')], confidence="medium",
            notes="package.json próprio, fora de workspace declarado"))
    return modulos


# --------------------------------------------------------------------- Python

def detectar_python(raiz: pathlib.Path) -> list[Modulo]:
    modulos: list[Modulo] = []
    for manifesto in ("pyproject.toml", "setup.py"):
        for arq in sorted(caminhar(raiz, manifesto)):
            if arq.parent.resolve() == raiz.resolve():
                continue                                    # o próprio projeto, não um módulo
            modulos.append(Modulo(
                kebab(arq.parent.name), arq.parent.name, [rel(arq.parent, raiz)],
                "python-package", [evidencia(arq, raiz, "name")]))
    return modulos


# ------------------------------------------------------------------------- Go

def detectar_go(raiz: pathlib.Path) -> list[Modulo]:
    gomod = raiz / "go.mod"
    if not gomod.is_file():
        return []
    modulos = []
    for destino in subdiretorios(raiz / "cmd"):
        modulos.append(Modulo(
            kebab(destino.name), destino.name, [rel(destino, raiz)], "go-package",
            [evidencia(gomod, raiz, "module"), evidencia(destino / "main.go", raiz, "func main")]))
    for destino in subdiretorios(raiz):
        if destino.name in ("cmd",) or not any(destino.rglob("*.go")):
            continue
        modulos.append(Modulo(
            kebab(destino.name), destino.name, [rel(destino, raiz)], "go-package",
            [evidencia(gomod, raiz, "module")], confidence="medium",
            notes="pacote de topo inferido do layout; confirme se é módulo ou camada"))
    return modulos


# -------------------------------------------------------------------- Compose

def detectar_compose(raiz: pathlib.Path) -> list[Modulo]:
    modulos: list[Modulo] = []
    for nome in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        arq = raiz / nome
        if not arq.is_file():
            continue
        conteudo = linhas(arq)
        dentro = False
        servico = None
        linha_servico = 0
        for n, linha in enumerate(conteudo, 1):
            if re.match(r"^services:\s*$", linha):
                dentro = True
                continue
            if dentro and re.match(r"^\S", linha):
                dentro = False
            if not dentro:
                continue
            m = re.match(r"^\s{2}([A-Za-z0-9_.-]+):\s*$", linha)
            if m:
                servico, linha_servico = m.group(1), n
                continue
            ctx = re.match(r"\s*context:\s*(\S+)", linha)
            if servico and ctx:
                destino = (arq.parent / ctx.group(1)).resolve()
                if destino.is_dir() and destino != raiz.resolve():
                    modulos.append(Modulo(
                        kebab(servico), servico, [rel(destino, raiz)], "service",
                        [{"file": rel(arq, raiz), "line": linha_servico,
                          "excerpt": conteudo[linha_servico - 1].strip()[:300],
                          "derivedFrom": "manifest"}],
                        confidence="medium",
                        notes="YAML lido por heurística de indentação, não por parser"))
                servico = None
    return modulos


DETECTORES = [
    ("manifest", detectar_dotnet), ("manifest", detectar_maven), ("manifest", detectar_gradle),
    ("manifest", detectar_node), ("manifest", detectar_node_subprojeto),
    ("manifest", detectar_django), ("manifest", detectar_python),
    ("manifest", detectar_go), ("manifest", detectar_compose),
]


# ------------------------------------------------------ fallback: sem fronteira

def analisar_layout(raiz: pathlib.Path) -> tuple[list[dict], list[str]]:
    """Sem manifesto que declare módulos, olha o layout — e diz o que vê, sem inventar."""
    bases = [raiz]
    for interno in ("src", "app", "lib", "internal"):
        if (raiz / interno).is_dir():
            bases.append(raiz / interno)
    candidatos: list[pathlib.Path] = []
    for base in bases:
        candidatos.extend(subdiretorios(base))

    camadas, assuntos = [], []
    for d in candidatos:
        (camadas if d.name.lower() in NOMES_DE_CAMADA else assuntos).append(d)

    naoatribuidos = [{"path": rel(d, raiz),
                      "reason": "nome de camada, não de assunto — agrupa por tipo técnico"}
                     for d in camadas]
    naoatribuidos += [{"path": rel(d, raiz),
                       "reason": "diretório de assunto sem manifesto que o declare módulo"}
                      for d in assuntos]
    perguntas = []
    if assuntos:
        perguntas.append(
            "Diretórios de assunto sem manifesto: " + ", ".join(rel(d, raiz) for d in assuntos[:12])
            + " — o module-scout precisa dizer se são módulos ou pastas de conveniência.")
    if camadas and not assuntos:
        perguntas.append(
            "Layout é por camada (" + ", ".join(d.name for d in camadas[:8])
            + "): não há fronteira de módulo a detectar. Decomponha por domínio a partir dos "
              "pontos de entrada, não pelo diretório.")
    return naoatribuidos, perguntas


EXTENSOES_DE_CODIGO = {
    ".py", ".cs", ".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".go", ".rb", ".php",
    ".rs", ".swift", ".c", ".cpp", ".h", ".sql", ".sh",
}


def fora_dos_modulos(raiz: pathlib.Path, modulos: list[Modulo]) -> list[dict]:
    """Diretório com código que não pertence a nenhum módulo detectado.

    Achar módulos não autoriza a calar sobre o resto: `config/`, `scripts/` e afins
    contêm código que participa das jornadas. Omiti-los faria o mapa **parecer**
    completo — que é o defeito que este repositório inteiro existe para não cometer.
    """
    cobertos = {m.paths[0] for m in modulos}
    fora: list[dict] = []
    for d in subdiretorios(raiz):
        caminho = rel(d, raiz)
        if caminho in cobertos or any(c == caminho or c.startswith(caminho + "/") for c in cobertos):
            continue
        tem_codigo = any(p.suffix in EXTENSOES_DE_CODIGO for p in caminhar(d, "*") if p.is_file())
        if not tem_codigo:
            continue
        motivo = ("nome de camada, não de assunto — agrupa por tipo técnico"
                  if d.name.lower() in NOMES_DE_CAMADA
                  else "tem código e não pertence a nenhum módulo detectado")
        fora.append({"path": caminho, "reason": motivo})
    return fora


# ------------------------------------------------------------------- montagem

def commit_de(raiz: pathlib.Path) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(raiz), "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def linguagens(raiz: pathlib.Path) -> list[str]:
    mapa = {".cs": "C#", ".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript",
            ".js": "JavaScript", ".java": "Java", ".kt": "Kotlin", ".go": "Go",
            ".rb": "Ruby", ".php": "PHP", ".rs": "Rust", ".swift": "Swift", ".c": "C",
            ".cpp": "C++"}
    contagem: dict[str, int] = {}
    for p in caminhar(raiz, "*"):
        if p.is_file() and p.suffix in mapa:
            contagem[mapa[p.suffix]] = contagem.get(mapa[p.suffix], 0) + 1
    return [k for k, _ in sorted(contagem.items(), key=lambda kv: -kv[1])[:5]]


def descobrir(raiz: pathlib.Path, nome: str | None = None, slug: str | None = None) -> dict:
    modulos: list[Modulo] = []
    metodos: set[str] = set()
    for metodo, detector in DETECTORES:
        achados = detector(raiz)
        if achados:
            metodos.add(metodo)
            modulos.extend(achados)

    # Mesmo diretório achado por dois detectores: fica o primeiro, o outro vira nota.
    por_caminho: dict[str, Modulo] = {}
    for m in modulos:
        chave = m.paths[0]
        if chave in por_caminho:
            existente = por_caminho[chave]
            existente.notes = ((existente.notes + "; ") if existente.notes else "") + \
                f"também detectado como {m.kind}"
            continue
        por_caminho[chave] = m

    # ids duplicados quebram a chave de organização — desambigua pelo caminho.
    finais: list[Modulo] = []
    usados: set[str] = set()
    for m in sorted(por_caminho.values(), key=lambda x: x.paths[0]):
        ident = m.id
        if ident in usados:
            ident = kebab(m.paths[0].replace("/", "-"))
            sufixo = 2
            while ident in usados:
                ident, sufixo = f"{m.id}-{sufixo}", sufixo + 1
        usados.add(ident)
        m.id = ident
        finais.append(m)

    validos = {m.id for m in finais}
    for m in finais:
        m.depends_on = [d for d in m.depends_on if d in validos and d != m.id]

    if finais:
        naoatribuidos, perguntas = fora_dos_modulos(raiz, finais), []
        metodos.add("directory-layout")
    else:
        naoatribuidos, perguntas = analisar_layout(raiz)

    detection = {
        "tool": f"discover_modules.py {VERSAO}",
        "method": sorted(metodos) or ["directory-layout"],
        "boundaryFound": bool(finais),
        "limitations": [
            "Fronteiras vêm de manifesto e layout; não há grafo de imports — dependsOn só existe "
            "onde o manifesto declara a dependência (.NET ProjectReference, workspaces Node).",
            "YAML (compose, pnpm) é lido por heurística de linha, não por parser.",
            "Nome e criticidade de negócio são julgamento: o module-scout precisa confirmar.",
        ],
    }
    doc = {
        "schemaVersion": "1.0",
        "project": {
            "name": nome or raiz.resolve().name,
            "slug": slug or kebab(raiz.resolve().name),
            "root": str(raiz.resolve()),
        },
        "detection": detection,
        "modules": [m.dict() for m in finais],
    }
    commit = commit_de(raiz)
    if commit:
        doc["project"]["commit"] = commit
    langs = linguagens(raiz)
    if langs:
        doc["project"]["languages"] = langs
    if naoatribuidos:
        doc["unassigned"] = naoatribuidos
    if perguntas:
        doc["openQuestions"] = perguntas
    return doc


# ------------------------------------------------------------------ validação

def validar(caminho: pathlib.Path) -> int:
    try:
        import jsonschema
    except ImportError:
        for sp in sorted((REPO_ROOT / ".venv" / "lib").glob("python*/site-packages")):
            sys.path.insert(0, str(sp))
        try:
            import jsonschema
        except ImportError:
            print("ERRO: dependência 'jsonschema' ausente "
                  f"(pip install -r {REPO_ROOT / 'requirements.txt'})", file=sys.stderr)
            return 1
    try:
        doc = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[ERRO] {caminho}: {exc}")
        return 1
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    erros = sorted(jsonschema.Draft202012Validator(schema).iter_errors(doc),
                   key=lambda e: list(e.path))
    for err in erros:
        print(f"[ERRO] {caminho}: schema @ {'/'.join(str(p) for p in err.path) or '(raiz)'}: {err.message}")

    ids = [m.get("id") for m in doc.get("modules", [])]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        print(f"[ERRO] {caminho}: id de módulo duplicado: {dup!r}")
        erros.append(dup)
    conhecidos = set(ids)
    for m in doc.get("modules", []):
        for dep in m.get("dependsOn", []):
            if dep not in conhecidos:
                print(f"[ERRO] {caminho}: módulo {m['id']!r} depende de {dep!r}, que não existe no mapa")
                erros.append(dep)
    if not doc.get("modules") and doc.get("detection", {}).get("boundaryFound") is not False:
        print(f"[ERRO] {caminho}: mapa sem módulos precisa declarar boundaryFound: false")
        erros.append("boundary")

    if not erros:
        n = len(doc.get("modules", []))
        print(f"[OK] {caminho}: {n} módulo(s)")
    return 1 if erros else 0


# ---------------------------------------------------------------------- saída

def tabela(doc: dict) -> str:
    linhas_saida = [f"projeto: {doc['project']['name']}  ({doc['project']['slug']})",
                    f"raiz:    {doc['project']['root']}"]
    if doc["project"].get("languages"):
        linhas_saida.append(f"linguagens: {', '.join(doc['project']['languages'])}")
    linhas_saida.append("")
    mods = doc.get("modules", [])
    if not mods:
        linhas_saida.append("NENHUMA FRONTEIRA DE MÓDULO DETECTADA.")
        linhas_saida.append("Módulo inventado é pior que módulo ausente: decomponha por domínio")
        linhas_saida.append("a partir dos pontos de entrada, não pelo diretório.")
    else:
        largura = max([len(m["id"]) for m in mods] + [len("módulo")])
        linhas_saida.append(f"{'módulo'.ljust(largura)}  {'tipo':<18} {'conf':<7} caminho")
        linhas_saida.append(f"{'-' * largura}  {'-' * 18} {'-' * 7} -------")
        for m in mods:
            linhas_saida.append(f"{m['id'].ljust(largura)}  {m['kind']:<18} "
                                f"{m['confidence']:<7} {m['paths'][0]}")
            if m.get("dependsOn"):
                linhas_saida.append(f"{' ' * largura}  └─ depende de: {', '.join(m['dependsOn'])}")
        linhas_saida.append(f"\n{len(mods)} módulo(s).")
    if doc.get("unassigned"):
        linhas_saida.append(f"\nnão atribuídos ({len(doc['unassigned'])}):")
        for u in doc["unassigned"][:20]:
            linhas_saida.append(f"  {u['path']}  — {u['reason']}")
    if doc.get("openQuestions"):
        linhas_saida.append("\nem aberto (para o module-scout):")
        for q in doc["openQuestions"]:
            linhas_saida.append(f"  - {q}")
    linhas_saida.append("\nlimites desta detecção:")
    for lim in doc["detection"]["limitations"]:
        linhas_saida.append(f"  - {lim}")
    return "\n".join(linhas_saida)


def main() -> int:
    ap = argparse.ArgumentParser(description="Descobre os módulos do projeto analisado.")
    ap.add_argument("raiz", nargs="?", help="raiz do projeto a analisar")
    ap.add_argument("--json", metavar="ARQUIVO", help="grava o modules.json")
    ap.add_argument("--nome", help="nome legível do projeto")
    ap.add_argument("--slug", help="slug do projeto (padrão: kebab-case do diretório)")
    ap.add_argument("--validar", metavar="ARQUIVO", help="valida um modules.json existente")
    args = ap.parse_args()

    if args.validar:
        return validar(pathlib.Path(args.validar))
    if not args.raiz:
        ap.error("informe a raiz do projeto ou use --validar")

    raiz = pathlib.Path(args.raiz)
    if not raiz.is_dir():
        print(f"diretório não encontrado: {raiz}", file=sys.stderr)
        return 1

    doc = descobrir(raiz, args.nome, args.slug)
    if args.json:
        destino = pathlib.Path(args.json)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[gravado] {destino}")
    print(tabela(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
