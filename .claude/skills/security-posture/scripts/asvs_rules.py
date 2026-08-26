#!/usr/bin/env python3
"""Catálogo ASVS/OWASP e validação de achados de segurança.

Duas responsabilidades:

  1. **Consulta** — expõe os requisitos ASVS (nível 1 e 2) e as categorias OWASP
     como dados consultáveis, para o analista citar o código certo em vez de
     escrever de memória.

  2. **Validação** — confere que todo código ASVS citado num achado EXISTE no
     catálogo. É o análogo do `verify_evidence.py` para referência normativa:
     citar `ASVS 2.1.1` num relatório quando esse requisito não existe manda
     quem for corrigir procurar a exigência errada. Código inventado é erro.

Uso como biblioteca:
    from asvs_rules import Catalogo
    cat = Catalogo()
    cat.requisito("V6.2.2").texto
    cat.por_owasp("A05:2025")
    cat.validar_codigos(["V1.2.1", "V99.9.9"])   # -> ["V99.9.9"]

Uso como CLI:
    python3 asvs_rules.py --listar
    python3 asvs_rules.py --owasp A05:2025
    python3 asvs_rules.py --validar findings.json
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from dataclasses import dataclass

AQUI = pathlib.Path(__file__).resolve().parent
CATALOGO_PADRAO = AQUI.parent / "data" / "asvs-catalog.json"


@dataclass(frozen=True)
class Requisito:
    id: str
    capitulo: str
    nivel: int
    owasp: str
    cwe: tuple
    texto: str
    sinais: tuple

    def __str__(self) -> str:
        return f"ASVS {self.id} (L{self.nivel}, {self.owasp}): {self.texto}"


class Catalogo:
    """Carrega e indexa o catálogo ASVS/OWASP."""

    def __init__(self, caminho: pathlib.Path | None = None):
        self.caminho = pathlib.Path(caminho or CATALOGO_PADRAO)
        try:
            bruto = json.loads(self.caminho.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"ERRO: catálogo ilegível em {self.caminho}: {exc}")

        self.meta = bruto.get("_meta", {})
        self.owasp: dict = bruto.get("owasp", {})
        self._req: dict[str, Requisito] = {}
        for r in bruto.get("requisitos", []):
            req = Requisito(
                id=r["id"], capitulo=r.get("cap", ""), nivel=int(r.get("nivel", 1)),
                owasp=r.get("owasp", ""), cwe=tuple(r.get("cwe", [])),
                texto=r.get("texto", ""), sinais=tuple(r.get("sinais", [])),
            )
            self._req[req.id] = req

    # ------------------------------------------------------------------ consulta

    @property
    def versao(self) -> str:
        return self.meta.get("catalogVersion", "desconhecida")

    @property
    def ids_conferidos(self) -> bool:
        """Se False, os códigos vieram de semente e não do texto oficial."""
        return bool(self.meta.get("idsVerified", False))

    def descricao(self) -> str:
        selo = "conferidos" if self.ids_conferidos else "NÃO CONFERIDOS contra o texto oficial"
        return (f"catálogo {self.versao} · ASVS {self.meta.get('asvsRelease','?')} · "
                f"OWASP {self.meta.get('owaspRelease','?')} · códigos {selo}")

    def requisito(self, codigo: str) -> Requisito | None:
        return self._req.get(self._normalizar(codigo))

    def por_owasp(self, categoria: str) -> list[Requisito]:
        return [r for r in self._req.values() if r.owasp == categoria]

    def por_nivel(self, nivel: int) -> list[Requisito]:
        return [r for r in self._req.values() if r.nivel <= nivel]

    def nome_owasp(self, categoria: str) -> str:
        d = self.owasp.get(categoria)
        return f"{categoria} — {d['pt']}" if d else categoria

    def todos(self) -> list[Requisito]:
        return sorted(self._req.values(), key=lambda r: (r.capitulo, r.id))

    @staticmethod
    def _normalizar(codigo: str) -> str:
        """Aceita 'ASVS V6.2.2', 'V6.2.2' e '6.2.2'."""
        c = codigo.strip().upper().removeprefix("ASVS").strip()
        return c if c.startswith("V") else f"V{c}"

    # ---------------------------------------------------------------- validação

    def validar_codigos(self, codigos) -> list[str]:
        """Devolve os códigos que NÃO existem no catálogo."""
        return [c for c in codigos if self.requisito(c) is None]

    def validar_achados(self, doc: dict) -> list[str]:
        """Confere códigos ASVS e categorias OWASP de um documento de achados."""
        problemas: list[str] = []
        for f in doc.get("findings", []):
            fid = f.get("id", "?")
            inexistentes = self.validar_codigos(f.get("asvs", []))
            for c in inexistentes:
                problemas.append(f"{fid}: requisito ASVS inexistente no catálogo: {c!r}")
            cat = f.get("category")
            if cat and cat not in self.owasp:
                problemas.append(f"{fid}: categoria OWASP desconhecida: {cat!r}")
            # coerência: o requisito citado pertence à categoria declarada?
            for c in f.get("asvs", []):
                req = self.requisito(c)
                if req and cat and req.owasp != cat:
                    problemas.append(
                        f"{fid}: ASVS {req.id} pertence a {req.owasp}, mas o achado foi "
                        f"classificado em {cat} — corrija a categoria ou o requisito")
        return problemas


def main() -> int:
    ap = argparse.ArgumentParser(description="Catálogo ASVS/OWASP e validação de achados.")
    ap.add_argument("--catalogo", help="caminho alternativo do catálogo")
    ap.add_argument("--listar", action="store_true", help="lista os requisitos")
    ap.add_argument("--nivel", type=int, choices=[1, 2], help="filtra por nível ASVS")
    ap.add_argument("--owasp", help="filtra por categoria OWASP (ex.: A05:2025)")
    ap.add_argument("--validar", help="arquivo de achados a validar")
    args = ap.parse_args()

    cat = Catalogo(args.catalogo)
    print(cat.descricao())
    if not cat.ids_conferidos:
        print("AVISO: os códigos deste catálogo são semente e precisam ser conferidos "
              "contra owasp.org/ASVS antes de uso em avaliação real.\n")

    if args.validar:
        try:
            doc = json.loads(pathlib.Path(args.validar).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"ERRO: {exc}", file=sys.stderr)
            return 1
        problemas = cat.validar_achados(doc)
        if problemas:
            for p in problemas:
                print(f"  ERRO {p}")
            print(f"\n{len(problemas)} referência(s) normativa(s) inválida(s).")
            return 1
        n = len(doc.get("findings", []))
        print(f"{n} achado(s): todas as referências ASVS e OWASP existem no catálogo.")
        return 0

    reqs = cat.todos()
    if args.owasp:
        reqs = [r for r in reqs if r.owasp == args.owasp]
    if args.nivel:
        reqs = [r for r in reqs if r.nivel <= args.nivel]
    if args.listar or args.owasp or args.nivel:
        cap_atual = None
        for r in reqs:
            if r.capitulo != cap_atual:
                cap_atual = r.capitulo
                nome = cat.meta.get("asvsChapters5", {}).get(cap_atual, "")
                print(f"\n{cap_atual} — {nome}")
            print(f"  {r.id:<9} L{r.nivel}  {cat.nome_owasp(r.owasp):<42} {r.texto}")
        print(f"\n{len(reqs)} requisito(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
