#!/usr/bin/env python3
"""Converte spec.json em diagrama de sequência (Mermaid ou PlantUML).

Uso:
    python3 spec_to_diagram.py docs/meu-projeto/sequence/specs/criacao-usuario.spec.json
    python3 spec_to_diagram.py --format plantuml <spec>
    python3 spec_to_diagram.py docs/meu-projeto/                 # todos do projeto
    python3 spec_to_diagram.py                                   # todos os projetos (docs/)

Renderização é determinística: NUNCA escreva o diagrama à mão, gere com este
script e cole o bloco resultante no Markdown do fluxo.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ARROW_MERMAID = {
    "synchronous": "->>",
    "asynchronous": "-)",
    "return": "-->>",
    "self": "->>",
    "create": "->>",
    "destroy": "-x",
}
ARROW_PLANTUML = {
    "synchronous": "->",
    "asynchronous": "->>",
    "return": "-->",
    "self": "->",
    "create": "->",
    "destroy": "->x",
}
MERMAID_ACTOR_KEYWORD = {"user": "actor", "external": "actor"}
PLANTUML_SHAPE = {
    "user": "actor", "external": "actor", "database": "database",
    "queue": "queue", "cache": "collections", "thirdparty": "boundary",
}


def esc_mermaid(text: str) -> str:
    return (text or "").replace("\n", " ").replace(";", ",").replace("#", "＃")


def esc_plantuml(text: str) -> str:
    return (text or "").replace("\n", "\\n")



def _frag_text(frag: dict, head: dict) -> str:
    """Rótulo da primeira ramificação: junta label do fragmento e condição do ramo.

    Sem isso a condição do primeiro ramo some do diagrama sempre que o fragmento
    tem label — o leitor vê 'alt tem permissão?' seguido direto do 403, sem saber
    qual caso levou até ali.
    """
    label = (frag.get("label") or "").strip()
    cond = (head.get("condition") or "").strip()
    if cond.lower() == "else":
        cond = ""
    if label and cond and cond.lower() not in label.lower():
        return f"{label} — {cond}"
    return label or cond


def render(spec: dict, fmt: str) -> str:
    return _mermaid(spec) if fmt == "mermaid" else _plantuml(spec)


def _mermaid(spec: dict) -> str:
    out = ["sequenceDiagram", "    autonumber"]
    for actor in spec.get("actors", []):
        kw = MERMAID_ACTOR_KEYWORD.get(actor.get("type"), "participant")
        out.append(f'    {kw} {actor["id"]} as {esc_mermaid(actor["name"])}')
    out.extend(_mermaid_steps(spec.get("messages", []), 1))
    return "\n".join(out)


def _mermaid_steps(steps, depth: int) -> list[str]:
    pad = "    " * depth
    out: list[str] = []
    for step in steps or []:
        if "fragment" in step:
            frag = step["fragment"]
            kind = frag["type"]
            keyword = {"try": "critical"}.get(kind, kind)
            branches = [b for b in frag.get("branches", []) if b.get("messages")]
            if not branches:
                continue  # fragmento sem conteúdo não vira caixa no diagrama
            head = branches[0]
            out.append(f'{pad}{keyword} {esc_mermaid(_frag_text(frag, head))}')
            out.extend(_mermaid_steps(head.get("messages"), depth + 1))
            for branch in branches[1:]:
                sep = "option" if keyword == "critical" else ("and" if kind == "par" else "else")
                cond = branch.get("condition", "")
                cond = "" if cond.strip().lower() == "else" else esc_mermaid(cond)
                out.append(f"{pad}{sep} {cond}".rstrip())
                out.extend(_mermaid_steps(branch.get("messages"), depth + 1))
            out.append(f"{pad}end")
            continue
        arrow = ARROW_MERMAID.get(step.get("type"), "->>")
        label = esc_mermaid(step.get("label", ""))
        if step.get("payload"):
            label += f' ({esc_mermaid(step["payload"])})'
        out.append(f'{pad}{step["from"]}{arrow}{step["to"]}: {label}')
        if step.get("notes"):
            out.append(f'{pad}Note over {step["from"]},{step["to"]}: {esc_mermaid(step["notes"])}')
    return out


def _plantuml(spec: dict) -> str:
    out = ["@startuml", "autonumber", "skinparam responseMessageBelowArrow true"]
    for actor in spec.get("actors", []):
        shape = PLANTUML_SHAPE.get(actor.get("type"), "participant")
        out.append(f'{shape} "{esc_plantuml(actor["name"])}" as {actor["id"]}')
    out.extend(_plantuml_steps(spec.get("messages", []), 0))
    out.append("@enduml")
    return "\n".join(out)


def _plantuml_steps(steps, depth: int) -> list[str]:
    pad = "  " * depth
    out: list[str] = []
    for step in steps or []:
        if "fragment" in step:
            frag = step["fragment"]
            kind = {"try": "group"}.get(frag["type"], frag["type"])
            branches = [b for b in frag.get("branches", []) if b.get("messages")]
            if not branches:
                continue
            head = branches[0]
            out.append(f'{pad}{kind} {esc_plantuml(_frag_text(frag, head))}')
            out.extend(_plantuml_steps(head.get("messages"), depth + 1))
            for branch in branches[1:]:
                cond = branch.get("condition", "")
                cond = "" if cond.strip().lower() == "else" else esc_plantuml(cond)
                out.append(f"{pad}else {cond}".rstrip())
                out.extend(_plantuml_steps(branch.get("messages"), depth + 1))
            out.append(f"{pad}end")
            continue
        arrow = ARROW_PLANTUML.get(step.get("type"), "->")
        label = esc_plantuml(step.get("label", ""))
        if step.get("payload"):
            label += f' ({esc_plantuml(step["payload"])})'
        out.append(f'{pad}{step["from"]} {arrow} {step["to"]} : {label}')
        if step.get("notes"):
            out.append(f'{pad}note right: {esc_plantuml(step["notes"])}')
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*", default=["docs"])
    ap.add_argument("--format", choices=["mermaid", "plantuml"], default="mermaid")
    ap.add_argument("--all", action="store_true", help="expandir diretórios")
    args = ap.parse_args()

    files: list[pathlib.Path] = []
    for raw in (args.paths or ["docs"]):
        p = pathlib.Path(raw)
        files.extend(sorted(p.rglob("*.spec.json")) if p.is_dir() else [p])

    for path in files:
        spec = json.loads(path.read_text(encoding="utf-8"))
        if len(files) > 1:
            print(f"\n%% ---- {path} ----" if args.format == "mermaid" else f"\n' ---- {path} ----")
        print(render(spec, args.format))
    return 0


if __name__ == "__main__":
    sys.exit(main())
