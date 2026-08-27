#!/usr/bin/env python3
"""Verifica a evidência do que o agente produz contra o código analisado.

A promessa do agente é "evidência acima de plausibilidade: cada afirmação carrega
arquivo:linha". Este script é o que torna essa promessa verificável em vez de aspiracional.

Cobre os três contratos do repositório: specs de fluxo (`message.source`), achados de
segurança (`evidence[]`), o mapa de módulos (`modules[].evidence[]`) e o inventário de pontos
de entrada (`entrypoints[].source`) — fronteira de módulo ou rota sem âncora conferível é palpite
com aparência de manifesto.

Faz duas conferências independentes:

  A) ÂNCORA (exige `excerpt`, obrigatório a partir do specVersion 1.1)
     Compara o trecho gravado no momento da análise com a linha citada hoje:

       casa na linha citada ................ OK
       casa em OUTRA linha do arquivo ...... DESLOCADO   (--fix-lines corrige)
       não casa e o commit mudou ........... DEFASADO    (fila do /re-refresh)
       não casa e o commit é o mesmo ....... ERRADO      (nasceu errada)

  B) SANIDADE DA LINHA (não exige excerpt — funciona em specs 1.0)
     Classifica o que a linha citada realmente contém:

       linha em branco ..................... ERRO   (não é evidência de nada)
       só comentário ....................... AVISO  (pode ser, pode não ser)
       decorador (@app.route, @action) ..... OK     (costuma ser a MELHOR evidência)

Uso:
    python3 verify_evidence.py                       # docs/
    python3 verify_evidence.py docs/meu-projeto/
    python3 verify_evidence.py --fix-lines docs/     # corrige linhas deslocadas
    python3 verify_evidence.py --strict docs/        # DEFASADO também falha
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys

# --------------------------------------------------------------- classificação da linha

# Markdown e texto não têm "comentário": '#' é cabeçalho, '-' é lista — tudo é conteúdo.
SEM_COMENTARIO = {".md", ".markdown", ".txt", ".rst", ".adoc"}
MARCADORES_COMENTARIO = ("#", "//", "/*", "*/", "*", "<!--", "--", ";", '"""', "'''")


def classificar_linha(texto: str, sufixo: str) -> str:
    """-> 'branca' | 'comentario' | 'decorador' | 'codigo'"""
    t = texto.strip()
    if not t:
        return "branca"
    if t.startswith("@"):
        return "decorador"
    if sufixo.lower() in SEM_COMENTARIO:
        return "codigo"
    if t.startswith(MARCADORES_COMENTARIO):
        return "comentario"
    return "codigo"


def normalizar(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


# --------------------------------------------------------------- varredura de segredos

# Exigir `excerpt` aumenta o risco de transcrever segredo do alvo para dentro de docs/.
# A regra 5 do CLAUDE.md ("nenhum segredo na saída") passa a ter quem a verifique.
SEGREDOS = [
    ("chave AWS", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("chave privada", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("token tipo JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("chave de API (sk-)", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("token Slack", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("token GitHub", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("credencial em URL", re.compile(r"://[^\s/:@]+:[^\s/@]{4,}@")),
]


def varrer_segredos(raizes: list[pathlib.Path]) -> list[str]:
    achados: list[str] = []
    vistos: set[tuple] = set()
    for raiz in raizes:
        alvos = [raiz] if raiz.is_file() else [p for p in raiz.rglob("*") if p.suffix in (".md", ".json")]
        for arq in alvos:
            try:
                linhas = arq.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for n, linha in enumerate(linhas, 1):
                for rotulo, rx in SEGREDOS:
                    if rx.search(linha):
                        chave = (str(arq), n, rotulo)
                        if chave not in vistos:
                            vistos.add(chave)
                            achados.append(f"{arq}:{n}: possível {rotulo} transcrito na documentação")
    return achados


# --------------------------------------------------------------- coleta de evidência

def iter_sources(node, caminho="", dentro_de_mensagem=False):
    """Produz (source, jsonpath, é_de_mensagem) por toda a árvore.

    Cobre os contratos do repositório: os specs de fluxo, onde a evidência vive em
    `source`, e os achados de segurança e o mapa de módulos, onde ela vive em listas
    `evidence`. Um achado de segurança sem âncora verificável é tão inútil quanto um
    passo de fluxo sem ela.
    """
    if isinstance(node, dict):
        eh_msg = dentro_de_mensagem or ("from" in node and "to" in node and "label" in node)
        src = node.get("source")
        if isinstance(src, dict):
            yield src, caminho or "(raiz)", eh_msg
        for i, ev in enumerate(node.get("evidence") or []):
            if isinstance(ev, dict) and ev.get("file"):
                yield ev, f"{caminho}.evidence[{i}]" if caminho else f"evidence[{i}]", True
        for k, v in node.items():
            if k in ("source", "evidence"):
                continue
            yield from iter_sources(v, f"{caminho}.{k}" if caminho else k, eh_msg)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from iter_sources(v, f"{caminho}[{i}]", dentro_de_mensagem)


def head_do_alvo(root: pathlib.Path) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def mesmo_commit(registrado: str | None, atual: str | None) -> bool | None:
    if not registrado or not atual:
        return None
    a, b = registrado.strip(), atual.strip()
    n = min(len(a), len(b))
    return a[:n] == b[:n]


class Contagem:
    CAMPOS = ["OK", "DESLOCADO", "DEFASADO", "ERRADO", "SEM_ANCORA", "PULADO", "LINHA_BRANCA", "LINHA_COMENTARIO"]

    def __init__(self):
        self.n = {c: 0 for c in self.CAMPOS}

    def mais(self, chave: str) -> None:
        self.n[chave] += 1

    def total(self) -> int:
        return sum(self.n[c] for c in ("OK", "DESLOCADO", "DEFASADO", "ERRADO", "SEM_ANCORA", "PULADO"))


def verificar_spec(path: pathlib.Path, corrigir: bool, cont: Contagem) -> tuple[list[str], bool]:
    problemas: list[str] = []
    mudou = False
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"spec ilegível: {exc}"], False

    proj = doc.get("project") or {}
    root_txt = proj.get("root")
    root = pathlib.Path(root_txt) if root_txt else None
    commit_registrado = (doc.get("provenance") or {}).get("commit") or proj.get("commit")

    if not root or not root.is_dir():
        motivo = "project.root ausente no spec" if not root else f"projeto analisado não está nesta máquina ({root})"
        n = sum(1 for _ in iter_sources(doc))
        for _ in range(n):
            cont.mais("PULADO")
        problemas.append(f"PULADO: {motivo} — {n} evidência(s) não verificada(s)")
        return problemas, False

    commit_atual = head_do_alvo(root)
    igual = mesmo_commit(commit_registrado, commit_atual)
    cache: dict[pathlib.Path, list[str]] = {}

    for src, loc, _eh_msg in iter_sources(doc):
        arquivo = src.get("file")
        linha = src.get("line")
        if not arquivo:
            continue
        alvo = root / arquivo
        if not alvo.is_file():
            cont.mais("ERRADO")
            problemas.append(f"ERRADO {loc}: arquivo não existe no alvo: {arquivo}")
            continue
        if alvo not in cache:
            try:
                cache[alvo] = alvo.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError as exc:
                cont.mais("PULADO")
                problemas.append(f"PULADO {loc}: {arquivo} ilegível ({exc})")
                continue
        linhas = cache[alvo]

        if not isinstance(linha, int) or not (1 <= linha <= len(linhas)):
            cont.mais("ERRADO")
            problemas.append(f"ERRADO {loc}: linha {linha} fora de {arquivo} (tem {len(linhas)} linhas)")
            continue

        conteudo = linhas[linha - 1]
        excerpt = src.get("excerpt")

        # A âncora decide primeiro. Só faz sentido julgar o CONTEÚDO da linha quando
        # acreditamos que ela é a linha certa — se a âncora diz que o código andou,
        # reclamar que "a linha está em branco" é descrever o passado.
        veredito_ancora = None
        if excerpt:
            alvo_norm = normalizar(excerpt)
            if normalizar(conteudo) == alvo_norm or alvo_norm in normalizar(conteudo):
                veredito_ancora = "OK"
            else:
                veredito_ancora = "MOVEU"

        if veredito_ancora in (None, "OK"):
            classe = classificar_linha(conteudo, alvo.suffix)
            if classe == "branca":
                cont.mais("LINHA_BRANCA")
                problemas.append(f"ERRO {loc}: {arquivo}:{linha} é linha em branco — não é evidência de nada")
            elif classe == "comentario":
                cont.mais("LINHA_COMENTARIO")
                problemas.append(f"AVISO {loc}: {arquivo}:{linha} é só comentário — confirme se é a melhor evidência")

        if not excerpt:
            cont.mais("SEM_ANCORA")
            continue
        if veredito_ancora == "OK":
            cont.mais("OK")
            continue

        achadas = [i + 1 for i, l in enumerate(linhas) if alvo_norm and alvo_norm in normalizar(l)]
        if achadas:
            nova = min(achadas, key=lambda x: abs(x - linha))
            cont.mais("DESLOCADO")
            if corrigir:
                src["line"] = nova
                mudou = True
                problemas.append(f"DESLOCADO {loc}: {arquivo} linha {linha} -> {nova} (corrigido)")
            else:
                problemas.append(f"DESLOCADO {loc}: {arquivo}:{linha} — a âncora está na linha {nova} (use --fix-lines)")
        elif igual is False:
            cont.mais("DEFASADO")
            problemas.append(f"DEFASADO {loc}: {arquivo}:{linha} — âncora sumiu e o commit mudou "
                             f"({commit_registrado} -> {commit_atual[:7] if commit_atual else '?'})")
        else:
            cont.mais("ERRADO")
            problemas.append(f"ERRADO {loc}: {arquivo}:{linha} — âncora não existe no arquivo e o commit é o mesmo; "
                             "a referência nasceu errada")

    if mudou:
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return problemas, mudou


def main() -> int:
    ap = argparse.ArgumentParser(description="Verifica a evidência dos specs contra o código analisado.")
    ap.add_argument("paths", nargs="*", default=["docs"])
    ap.add_argument("--fix-lines", action="store_true", help="corrigir linhas deslocadas")
    ap.add_argument("--strict", action="store_true", help="DEFASADO e AVISO também falham")
    ap.add_argument("--no-secrets", action="store_true", help="pular a varredura de segredos")
    args = ap.parse_args()

    raizes = [pathlib.Path(p) for p in (args.paths or ["docs"])]
    specs: list[pathlib.Path] = []
    for r in raizes:
        if r.is_dir():
            specs.extend(sorted(r.rglob("*.spec.json")))
            specs.extend(sorted(r.rglob("findings.json")))
            specs.extend(sorted(r.rglob("modules.json")))
            specs.extend(sorted(r.rglob("entrypoints/*.json")))
            specs.extend(sorted(r.rglob("*.findings.json")))
        else:
            specs.append(r)
    if not specs:
        print(f"nenhum spec em {' '.join(map(str, raizes))}", file=sys.stderr)
        return 1

    cont = Contagem()
    falhas = 0
    for spec in specs:
        problemas, _ = verificar_spec(spec, args.fix_lines, cont)
        graves = [p for p in problemas if p.startswith(("ERRADO", "ERRO"))]
        avisos = [p for p in problemas if p.startswith(("DEFASADO", "AVISO", "DESLOCADO", "PULADO"))]
        if not problemas:
            print(f"[OK] {spec}")
        else:
            status = "ERRO" if graves else "AVISO"
            print(f"[{status}] {spec}")
            for p in problemas:
                print(f"  {p}")
        if graves or (args.strict and avisos):
            falhas += 1

    print("\n--- evidência ---")
    for chave in Contagem.CAMPOS:
        if cont.n[chave]:
            print(f"  {chave:<17} {cont.n[chave]}")
    verificaveis = cont.n["OK"] + cont.n["DESLOCADO"] + cont.n["DEFASADO"] + cont.n["ERRADO"]
    print(f"  {'TOTAL':<17} {cont.total()}  "
          f"({verificaveis} com âncora verificável, {cont.n['SEM_ANCORA']} sem âncora, {cont.n['PULADO']} pulados)")

    if not args.no_secrets:
        achados = varrer_segredos(raizes)
        print("\n--- segredos na documentação ---")
        if achados:
            for a in achados:
                print(f"  ERRO {a}")
            falhas += len(achados)
        else:
            print("  nenhum padrão de credencial encontrado")

    print(f"\n{len(specs)} spec(s) verificado(s), {falhas} com falha.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
