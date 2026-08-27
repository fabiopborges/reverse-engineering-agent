#!/usr/bin/env python3
"""Valida arquivos spec.json contra o schema e contra regras semânticas.

Uso:
    python3 validate_spec.py                                   # todos os projetos em docs/
    python3 validate_spec.py docs/meu-projeto/sequence/specs/
    python3 validate_spec.py --strict docs/                     # falha também em AVISO

Exige `jsonschema` (ver requirements.txt). NÃO há modo degradado: um validador
de reserva que checa menos cria a ilusão de verificação — foi assim que 16 specs
passaram como "válidos" sem que o schema jamais tivesse sido exercitado.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

SCHEMA_PATH = pathlib.Path(__file__).resolve().parent.parent / "schema" / "spec.schema.json"
REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]


def _bootstrap_venv() -> None:
    """Torna o .venv do repositório visível mesmo em shell sem o venv ativo.

    Sem isto, os comandos documentados (`python3 .claude/skills/.../script.py`)
    só funcionam em quem tem o venv ativado — e falham em cron, CI ou outro shell.
    """
    try:
        import jsonschema  # noqa: F401
        return
    except ImportError:
        pass
    for sp in sorted((REPO_ROOT / ".venv" / "lib").glob("python*/site-packages")):
        if sp.is_dir():
            sys.path.insert(0, str(sp))
            return


_bootstrap_venv()

try:
    import jsonschema
except ImportError:
    sys.exit(
        "ERRO: dependência 'jsonschema' ausente.\n"
        f"  Instale com:  pip install -r {REPO_ROOT / 'requirements.txt'}\n"
        "  (não há validador de reserva: validar menos e dizer OK é pior que falhar)"
    )

# Limites declarados em SKILL.md — aqui viram verificação, não prosa.
ATORES_MIN, ATORES_MAX = 3, 7
PASSOS_MIN, PASSOS_MAX = 5, 25


class Report:
    def __init__(self, path: pathlib.Path):
        self.path = path
        self.errors: list[str] = []
        self.warns: list[str] = []

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warns.append(msg)

    def render(self) -> str:
        status = "ERRO" if self.errors else ("AVISO" if self.warns else "OK")
        lines = [f"[{status}] {self.path}"]
        lines += [f"  ERRO  {m}" for m in self.errors]
        lines += [f"  AVISO {m}" for m in self.warns]
        return "\n".join(lines)


def iter_steps(steps, path="messages"):
    """Percorre passos recursivamente, produzindo (tipo, nó, jsonpath)."""
    for i, step in enumerate(steps or []):
        here = f"{path}[{i}]"
        if isinstance(step, dict) and "fragment" in step:
            frag = step["fragment"] or {}
            yield ("fragment", frag, here)
            for j, branch in enumerate(frag.get("branches") or []):
                if isinstance(branch, dict):
                    yield from iter_steps(branch.get("messages"), f"{here}.fragment.branches[{j}].messages")
        else:
            yield ("message", step, here)


def schema_validate(doc, rep: Report, validator) -> None:
    for err in sorted(validator.iter_errors(doc), key=lambda e: list(e.path)):
        loc = "/".join(str(p) for p in err.path) or "(raiz)"
        rep.error(f"schema @ {loc}: {err.message}")


_MAPAS: dict[str, dict | None] = {}


def mapa_de_modulos(path: pathlib.Path) -> dict | None:
    """docs/<slug>/.../x.spec.json -> conteúdo de docs/<slug>/modules.json, se existir.

    Sem o mapa não há o que conferir, e o validador se cala. Com ele, `module.id` passa a
    ser referência verificável como qualquer outra âncora.
    """
    partes = path.resolve().parts
    if "docs" not in partes:
        return None
    i = len(partes) - 1 - partes[::-1].index("docs")
    if i + 1 >= len(partes) - 1:
        return None
    raiz = pathlib.Path(*partes[: i + 2])
    chave = str(raiz)
    if chave not in _MAPAS:
        arq = raiz / "modules.json"
        try:
            _MAPAS[chave] = json.loads(arq.read_text(encoding="utf-8")) if arq.is_file() else None
        except (OSError, json.JSONDecodeError):
            _MAPAS[chave] = None
    return _MAPAS[chave]


def project_slug_from_path(path: pathlib.Path) -> str | None:
    """docs/<slug>/sequence/specs/x.spec.json -> <slug>"""
    parts = path.resolve().parts
    if "docs" in parts:
        i = len(parts) - 1 - parts[::-1].index("docs")
        if i + 1 < len(parts) - 1:
            return parts[i + 1]
    return None


def semantic_validate(doc, rep: Report, atores_do_projeto: dict) -> None:
    if not isinstance(doc, dict):
        return

    versao = doc.get("specVersion")
    actors = {a.get("id") for a in (doc.get("actors") or []) if isinstance(a, dict)}
    ids = [a.get("id") for a in (doc.get("actors") or []) if isinstance(a, dict)]
    for aid in {x for x in ids if ids.count(x) > 1}:
        rep.error(f"actor.id duplicado: {aid!r}")

    # Limites que a skill declara e que até agora ninguém verificava.
    n_atores = len(doc.get("actors") or [])
    if not (ATORES_MIN <= n_atores <= ATORES_MAX):
        rep.warn(f"{n_atores} atores — fora da faixa recomendada de {ATORES_MIN} a {ATORES_MAX}")

    used: set[str] = set()
    has_return = False
    n_passos = 0
    sem_excerpt: list[str] = []
    for kind, node, loc in iter_steps(doc.get("messages")):
        if kind != "message" or not isinstance(node, dict):
            continue
        n_passos += 1
        for side in ("from", "to"):
            ref = node.get(side)
            if ref is None:
                continue
            used.add(ref)
            if ref not in actors:
                rep.error(f"{loc}: '{side}' referencia actor inexistente: {ref!r}")
        if node.get("type") == "self" and node.get("from") != node.get("to"):
            rep.error(f"{loc}: type 'self' exige from == to")
        if node.get("type") == "return":
            has_return = True

        # Princípio nº 1 do agente: nada sem evidência. Isto era AVISO até agora.
        src = node.get("source")
        if not src:
            rep.error(f"{loc}: mensagem sem 'source' — toda afirmação precisa de arquivo:linha")
        elif not src.get("excerpt"):
            sem_excerpt.append(loc)

    # Agregado em 1.0 (senão são centenas de linhas idênticas); item a item em 1.1,
    # onde cada ocorrência é um erro que alguém precisa corrigir.
    if sem_excerpt:
        if versao == "1.0":
            rep.warn(
                f"{len(sem_excerpt)} de {n_passos} mensagens sem 'excerpt' — sem âncora de conteúdo "
                "não há como verificar a citação (tolerado em specVersion 1.0; regenerar em 1.1)"
            )
        else:
            for loc in sem_excerpt:
                rep.error(f"{loc}: 'source' sem 'excerpt' — sem âncora de conteúdo não há como verificar a citação")

    if not (PASSOS_MIN <= n_passos <= PASSOS_MAX):
        rep.warn(f"{n_passos} passos — fora da faixa recomendada de {PASSOS_MIN} a {PASSOS_MAX}")

    for orphan in sorted(actors - used):
        rep.warn(f"actor declarado mas nunca usado: {orphan!r}")
    if not has_return:
        rep.warn("nenhuma mensagem 'return' — o fluxo não descreve resposta ao chamador?")

    slug = doc.get("id")
    stem = rep.path.name.removesuffix(".spec.json").removesuffix(".json")
    if slug and stem and slug != stem:
        rep.warn(f"id {slug!r} difere do nome do arquivo {stem!r}")

    slug_proj = (doc.get("project") or {}).get("slug")
    folder = project_slug_from_path(rep.path)
    if slug_proj and folder and slug_proj != folder:
        rep.error(f"project.slug {slug_proj!r} não corresponde à pasta docs/{folder}/ — mova o arquivo ou corrija o slug")

    # --- módulo (1.2): a jornada precisa dizer a que módulo pertence, e o módulo precisa existir
    modulo = doc.get("module") or {}
    mapa = mapa_de_modulos(rep.path)
    ids_modulos = {m.get("id") for m in (mapa or {}).get("modules", [])}
    if versao == "1.2" and not modulo:
        rep.error("specVersion 1.2 exige 'module' — sem ele, a cobertura por módulo não fecha")
    elif not modulo and ids_modulos:
        rep.warn("o projeto tem modules.json e este spec não declara 'module' — "
                 "ele não conta para a cobertura de nenhum módulo")
    if modulo and ids_modulos and modulo.get("id") not in ids_modulos:
        rep.error(f"module.id {modulo.get('id')!r} não existe no modules.json do projeto")
    for atravessado in doc.get("crossesModules") or []:
        if ids_modulos and atravessado not in ids_modulos:
            rep.error(f"crossesModules cita {atravessado!r}, ausente do modules.json")
        if modulo and atravessado == modulo.get("id"):
            rep.error(f"crossesModules repete o módulo dono da jornada ({atravessado!r}) — "
                      "'crossesModules' é só para os OUTROS módulos atravessados")

    prov = doc.get("provenance") or {}
    if prov.get("confidence") == "low" and not doc.get("openQuestions"):
        rep.warn("confidence 'low' sem 'openQuestions' — registre o que ficou incerto")

    # Acumula para o relatório de divergência entre specs do mesmo projeto.
    if folder:
        ancora = (doc.get("entrypoint") or {}).get("source") or {}
        if ancora.get("file"):
            chave = (ancora["file"], ancora.get("line"))
            ENTRYPOINTS_DO_PROJETO.setdefault(folder, {}).setdefault(chave, []).append(
                (rep.path.name, (modulo or {}).get("id")))
        reg = atores_do_projeto.setdefault(folder, {})
        for a in (doc.get("actors") or []):
            if isinstance(a, dict) and a.get("id"):
                reg.setdefault(a["id"], {}).setdefault(a.get("name", ""), []).append(rep.path.name)


ENTRYPOINTS_DO_PROJETO: dict[str, dict] = {}


def relatar_pontos_de_entrada_repetidos() -> list[str]:
    """Dois specs partindo do mesmo ponto de entrada quase sempre são o mesmo fluxo rastreado
    duas vezes — o erro clássico de dividir a análise por módulo. Em módulos diferentes, é erro
    de propriedade: a jornada pertence ao módulo do seu ponto de entrada."""
    linhas: list[str] = []
    for slug, registro in sorted(ENTRYPOINTS_DO_PROJETO.items()):
        for (arquivo, linha), ocorrencias in sorted(registro.items(), key=lambda kv: str(kv[0])):
            if len(ocorrencias) < 2:
                continue
            quais = ", ".join(f"{nome}" + (f" [{mod}]" if mod else "") for nome, mod in ocorrencias)
            modulos = {mod for _, mod in ocorrencias if mod}
            grave = "ERRO " if len(modulos) > 1 else "AVISO"
            linhas.append(f"  {grave} [{slug}] {arquivo}:{linha} é ponto de entrada de {len(ocorrencias)} "
                          f"specs: {quais}" + (" — a jornada pertence ao módulo do seu ponto de entrada"
                                               if len(modulos) > 1 else ""))
    return linhas


def relatar_divergencia_de_atores(atores_do_projeto: dict) -> list[str]:
    """Mesmo id de ator com nomes diferentes entre specs do mesmo projeto."""
    linhas: list[str] = []
    for slug, registro in sorted(atores_do_projeto.items()):
        for aid, nomes in sorted(registro.items()):
            if len(nomes) > 1:
                detalhe = "; ".join(f"{n!r} em {', '.join(sorted(set(fs)))}" for n, fs in sorted(nomes.items()))
                linhas.append(f"  AVISO [{slug}] ator {aid!r} aparece com nomes diferentes: {detalhe}")
    return linhas


DEFAULT_ROOTS = ["docs"]


def collect(paths: list[str]) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for raw in paths:
        p = pathlib.Path(raw)
        if p.is_dir():
            out.extend(sorted(p.rglob("*.spec.json")))
        elif p.is_file():
            out.append(p)
        else:
            print(f"caminho inexistente, ignorado: {p}", file=sys.stderr)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Valida spec.json de fluxos.")
    ap.add_argument("paths", nargs="*", default=DEFAULT_ROOTS, help="arquivos .spec.json ou diretórios (padrão: docs/)")
    ap.add_argument("--strict", action="store_true", help="tratar avisos como falha")
    args = ap.parse_args()

    files = collect(args.paths or DEFAULT_ROOTS)
    if not files:
        print(f"nenhum spec encontrado em {' '.join(args.paths or DEFAULT_ROOTS)}", file=sys.stderr)
        return 1

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    # Dizer em que modo rodou: o modo silencioso foi o defeito que motivou esta reescrita.
    print(f"schema: {SCHEMA_PATH.name} {schema.get('$id', '')}")
    print(f"validador: jsonschema (Draft 2020-12){' · --strict' if args.strict else ''}")

    failed = 0
    current = None
    atores_do_projeto: dict = {}
    for path in files:
        slug = project_slug_from_path(path) or "(fora de docs/)"
        if slug != current:
            current = slug
            print(f"\n### projeto: {slug}")
        rep = Report(path)
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            rep.error(f"JSON inválido: {exc}")
            doc = None
        if doc is not None:
            schema_validate(doc, rep, validator)
            semantic_validate(doc, rep, atores_do_projeto)
        print(rep.render())
        if rep.errors or (args.strict and rep.warns):
            failed += 1

    divergencias = relatar_divergencia_de_atores(atores_do_projeto)
    repetidos = relatar_pontos_de_entrada_repetidos()
    if divergencias or repetidos:
        print("\n### consistência entre specs do mesmo projeto")
        print("\n".join(divergencias + repetidos))
    if any(l.strip().startswith("ERRO") for l in repetidos):
        failed += 1

    print(f"\n{len(files)} spec(s) verificado(s), {failed} com falha.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
