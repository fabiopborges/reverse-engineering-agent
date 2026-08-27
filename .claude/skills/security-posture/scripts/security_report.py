#!/usr/bin/env python3
"""Gera o security-posture-report.md a partir de achados estruturados.

A classe `ReportGenerator` recebe um documento de achados validado e monta as
cinco seções obrigatórias. Nada aqui é opinião do modelo: score, ordenação da
matriz de decisão, cores do mapa de ataque e agrupamento por categoria são
determinísticos e reproduzíveis a partir do mesmo JSON.

Uso:
    python3 security_report.py findings.json
    python3 security_report.py findings.json -o security-posture-report.md
    python3 security_report.py findings.json --validar-apenas
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from datetime import date

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from asvs_rules import Catalogo  # noqa: E402

SCHEMA = AQUI.parent / "schema" / "findings.schema.json"

# Peso de cada severidade no desconto do score. Documentado no relatório para
# que ninguém precise ler o código para entender a nota.
PESO_SEVERIDADE = {"critical": 25, "high": 12, "medium": 5, "low": 2, "info": 0}
ORDEM_SEVERIDADE = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
ROTULO_SEVERIDADE = {"critical": "Crítica", "high": "Alta", "medium": "Média", "low": "Baixa", "info": "Informativa"}
ROTULO_STATUS = {"effective": "efetivo", "weak": "fraco", "broken": "quebrado", "absent": "ausente", "unknown": "desconhecido"}
QUEBRADO = {"broken", "absent"}
ROTULO_KIND = {"remediation": "Correção Direta no Código", "perimeter": "Mitigação via Perímetro",
               "detection": "Observabilidade e Detecção", "process": "Mudança de Processo"}


def mapa_de_modulos(findings_path: pathlib.Path) -> dict:
    """docs/<slug>/security/findings.json -> módulos declarados em docs/<slug>/modules.json.

    O mapa é o denominador da avaliação: sem ele dá para contar achados, não dá para dizer
    quanto do sistema foi olhado.
    """
    for base in (findings_path.resolve().parent, findings_path.resolve().parent.parent):
        arq = base / "modules.json"
        if arq.is_file():
            try:
                doc = json.loads(arq.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return {}
            return {m["id"]: m for m in doc.get("modules", []) if m.get("id")}
    return {}


def _mm(texto: str) -> str:
    """Escapa o que quebra rótulo de nó Mermaid."""
    return (texto or "").replace('"', "'").replace("\n", " ").replace("[", "(").replace("]", ")")


class ReportGenerator:
    def __init__(self, doc: dict, catalogo: Catalogo | None = None, modulos: dict | None = None):
        self.doc = doc
        self.modulos = modulos or {}
        self.cat = catalogo or Catalogo()
        self.findings = doc.get("findings", [])
        self.target = doc.get("target", {})
        self.controls = doc.get("controls", [])
        self.supply = doc.get("supplyChain", {})
        self.recs = doc.get("recommendations", [])
        self.prov = doc.get("provenance", {})

    # ------------------------------------------------------------------ cálculo

    def score(self) -> tuple[int, list[str], float]:
        """0 a 100. Devolve a nota, a memória de cálculo e o desconto acumulado.

        O desconto é devolvido junto de propósito: com muitos achados a nota satura
        em 0, e duas avaliações saturadas ficam indistinguíveis. Corrigir cinco
        falhas precisa mover ALGUM número, senão o score não mede progresso — e um
        score que não mede progresso não serve para acompanhar remediação.
        """
        desconto = 0.0
        memoria = []
        for f in sorted(self.findings, key=lambda x: ORDEM_SEVERIDADE.get(x.get("severity", "info"), 9)):
            base = PESO_SEVERIDADE.get(f.get("severity", "info"), 0)
            if not base:
                continue
            expl = int(f.get("exploitability", 3))
            fator = 1 + (expl - 3) / 10          # 0,8 a 1,2
            parcela = base * fator
            desconto += parcela
            memoria.append(f"{f['id']} {f.get('severity')} ({base}) × explorabilidade {expl} ({fator:.1f}) = −{parcela:.1f}")
        nota = max(0, round(100 - desconto))
        return nota, memoria, desconto

    def criticidade_alvo(self) -> tuple[str, str]:
        sens = {a.get("sensitivity") for a in self.target.get("assets", [])}
        exposicao = self.target.get("exposure", "unknown")
        exposto = exposicao in ("internet", "intranet")
        if "critical" in sens and exposto:
            return "Crítica", f"ativo de sensibilidade crítica alcançável a partir de exposição {exposicao}"
        if "critical" in sens or ("high" in sens and exposto):
            return "Alta", f"ativo de alta sensibilidade com exposição {exposicao}"
        if "high" in sens or ("medium" in sens and exposto):
            return "Média", f"ativos de sensibilidade média a alta, exposição {exposicao}"
        return "Baixa", f"ativos de baixa sensibilidade, exposição {exposicao}"

    def cobertura_por_modulo(self) -> dict:
        """Avaliado, avaliado sem achado e não avaliado são três estados distintos.

        Um relatório que só mostra onde achou falha faz o resto do sistema parecer limpo.
        """
        avaliados = list(self.prov.get("modulesAssessed") or [])
        nao = {n["id"]: n.get("reason", "sem motivo declarado")
               for n in (self.prov.get("modulesNotAssessed") or [])}
        com_achado: dict[str, list] = {}
        for f in self.findings:
            if f.get("module"):
                com_achado.setdefault(f["module"], []).append(f)
        # Módulo com achado foi avaliado, mesmo que ninguém tenha listado.
        for mid in com_achado:
            if mid not in avaliados:
                avaliados.append(mid)
        universo = list(self.modulos) or sorted(set(avaliados) | set(nao))
        # Avaliação que não registrou módulo nenhum não avaliou zero módulos: ela não
        # registrou. Dizer "0 de 12 avaliados" seria afirmar o que não se sabe — o mesmo
        # defeito que o resto do repositório existe para evitar.
        declarada = bool(avaliados or nao)
        return {"universo": universo, "avaliados": sorted(set(avaliados)),
                "nao_avaliados": nao, "com_achado": com_achado, "declarada": declarada,
                "sem_modulo": [f for f in self.findings if not f.get("module")]}

    def por_categoria(self) -> dict:
        grupos: dict = {}
        for f in self.findings:
            grupos.setdefault(f.get("category", "sem-categoria"), []).append(f)
        for v in grupos.values():
            v.sort(key=lambda x: (ORDEM_SEVERIDADE.get(x.get("severity", "info"), 9),
                                  -(x.get("exploitability", 0) * x.get("technicalImpact", 0))))
        return dict(sorted(grupos.items(), key=lambda kv: min(
            ORDEM_SEVERIDADE.get(f.get("severity", "info"), 9) for f in kv[1])))

    # ------------------------------------------------------------------ seções

    def secao_dashboard(self) -> str:
        nota, memoria, desconto = self.score()
        saturou = desconto > 100
        crit, justificativa = self.criticidade_alvo()
        sev = {}
        for f in self.findings:
            sev[f.get("severity")] = sev.get(f.get("severity"), 0) + 1
        linha_sev = " · ".join(f"{ROTULO_SEVERIDADE.get(k, k)}: {v}"
                               for k, v in sorted(sev.items(), key=lambda kv: ORDEM_SEVERIDADE.get(kv[0], 9)))
        faixa = "crítico" if nota < 40 else "frágil" if nota < 60 else "aceitável com ressalvas" if nota < 80 else "sólido"

        out = ["## 1. Painel Executivo", ""]
        out += [f"| | |", "|---|---|",
                f"| **Score de Segurança** | **{nota}/100** ({faixa})"
                + (f" · desconto acumulado **{desconto:.0f}** — a nota saturou no piso" if saturou else "") + " |",
                f"| **Criticidade do Alvo** | **{crit}** — {justificativa} |",
                f"| **Achados** | {len(self.findings)} — {linha_sev or 'nenhum'} |"]
        cob = self.cobertura_por_modulo()
        if cob["universo"] and cob["declarada"]:
            dentro = [m for m in cob["avaliados"] if m in cob["universo"]]
            out.append(f"| **Cobertura por módulo** | **{len(dentro)} de {len(cob['universo'])}** "
                       f"avaliados · {len(cob['com_achado'])} com achado · "
                       f"{len(cob['universo']) - len(dentro)} não avaliados |")
        elif cob["universo"]:
            out.append(f"| **Cobertura por módulo** | **não declarada** — o projeto tem "
                       f"{len(cob['universo'])} módulo(s) mapeados e esta avaliação "
                       f"(findingsVersion {self.doc.get('findingsVersion', '?')}) não registrou "
                       "a qual módulo cada achado pertence |")
        if self.supply:
            n = len(self.supply.get("advisories", []))
            nao = len(self.supply.get("notAssessable", []))
            # "0 avisos" com 30 dependências sem versão fixada lê como cadeia limpa.
            extra = f" · {nao} sem versão fixada (não avaliáveis)" if nao else ""
            out.append(f"| **Cadeia de suprimentos** | {self.supply.get('dependencies', 0)} dependências · "
                       f"{n} aviso(s) conhecido(s){extra} |")
        out += [f"| **Catálogo normativo** | {self.cat.versao} · ASVS {self.cat.meta.get('asvsRelease','?')} · OWASP {self.cat.meta.get('owaspRelease','?')} |", ""]

        resumo = self.target.get("description", "").strip()
        if resumo:
            out += ["### Em três frases", "", resumo, ""]

        out += ["<details><summary>Como o score foi calculado</summary>", "",
                "Parte de 100 e desconta por achado: peso da severidade "
                "(crítica 25, alta 12, média 5, baixa 2) ajustado pela explorabilidade "
                "(fator 0,8 a 1,2). Sem curva, sem ponderação oculta.", ""]
        out += [f"- {m}" for m in memoria] or ["- nenhum desconto aplicado"]
        out += ["", f"**{nota} = 100 − {desconto:.0f}**", ""]
        if saturou:
            out += [f"O desconto ({desconto:.0f}) ultrapassa 100, então a nota saturou em 0. Duas avaliações "
                    "saturadas são indistinguíveis pela nota — acompanhe o **desconto acumulado**, que continua "
                    "caindo a cada falha corrigida.", ""]
        out += ["O score mede o que **foi avaliado**. Cobertura parcial está declarada na seção 6.",
                "", "</details>", ""]
        if not self.cat.ids_conferidos:
            out += ["> **Atenção:** os códigos ASVS deste relatório vêm de um catálogo semente "
                    "ainda não conferido contra o texto oficial publicado. Confirme antes de "
                    "usar as referências em plano de correção formal.", ""]
        return "\n".join(out)

    def secao_mapa(self) -> str:
        out = ["## 2. Mapa da Superfície de Ataque", "",
               "Caminho do dado não confiável até o ativo. **Vermelho** = controle quebrado ou "
               "ausente no caminho, confirmado por evidência.", "", "```mermaid", "flowchart LR"]

        controles = {c["id"]: c for c in self.controls}
        entradas = self.target.get("entrypoints", [])
        ativos = self.target.get("assets", [])

        if entradas:
            out.append("  subgraph ENTRADAS[Pontos de entrada]")
            for e in entradas:
                auth = {"yes": "autenticado", "no": "SEM AUTENTICAÇÃO", "partial": "parcial"}.get(e.get("authenticated", "unknown"), "auth?")
                out.append(f'    {e["id"]}["{_mm(e["reference"])}<br/><small>{e.get("exposure","?")} · {auth}</small>"]')
            out.append("  end")

        if controles:
            out.append("  subgraph CONTROLES[Controles]")
            for c in controles.values():
                forma = ("{{%s}}" % f'"{_mm(c["name"])}<br/><small>{ROTULO_STATUS.get(c["status"], c["status"])}</small>"')
                out.append(f'    {c["id"]}{forma}')
            out.append("  end")

        if ativos:
            out.append("  subgraph ATIVOS[Ativos críticos]")
            for a in ativos:
                out.append(f'    {a["id"]}[("{_mm(a["name"])}<br/><small>{a.get("kind","?")} · {a["sensitivity"]}</small>")]')
            out.append("  end")

        arestas_vermelhas = []
        idx = 0
        for c in controles.values():
            for e in c.get("guards", []):
                rotulo = "quebrado" if c["status"] in QUEBRADO else ""
                seta = "-.->|" + rotulo + "|" if rotulo else "-->"
                out.append(f'  {e} {seta} {c["id"]}')
                if c["status"] in QUEBRADO:
                    arestas_vermelhas.append(idx)
                idx += 1
            for a in c.get("protects", []):
                out.append(f'  {c["id"]} --> {a}')
                if c["status"] in QUEBRADO:
                    arestas_vermelhas.append(idx)
                idx += 1

        # entrada que alcança ativo sem controle nenhum no caminho
        guardadas = {e for c in controles.values() for e in c.get("guards", [])}
        for e in entradas:
            if e["id"] not in guardadas and ativos:
                for f in self.findings:
                    if e["id"] in (f.get("affectedEntrypoints") or []):
                        for a in (f.get("affectedAssets") or []):
                            out.append(f'  {e["id"]} -.->|sem controle| {a}')
                            arestas_vermelhas.append(idx)
                            idx += 1
                        break

        out += ["  classDef quebrado fill:#fee,stroke:#c00,stroke-width:2px,color:#900;",
                "  classDef ativo fill:#eef,stroke:#446;"]
        ruins = [c["id"] for c in controles.values() if c["status"] in QUEBRADO]
        if ruins:
            out.append(f'  class {",".join(ruins)} quebrado;')
        if ativos:
            out.append(f'  class {",".join(a["id"] for a in ativos)} ativo;')
        for i in sorted(set(arestas_vermelhas)):
            out.append(f"  linkStyle {i} stroke:#c00,stroke-width:2px;")
        out += ["```", ""]

        if ruins:
            out += ["**Controles comprometidos:**", ""]
            for c in controles.values():
                if c["status"] in QUEBRADO:
                    ev = c.get("source") or {}
                    ref = f" — `{ev.get('file')}:{ev.get('line')}`" if ev.get("file") else ""
                    out.append(f'- **{c["name"]}** ({ROTULO_STATUS[c["status"]]}){ref}. {c.get("notes","")}')
            out.append("")
        return "\n".join(out)

    def secao_achados(self) -> str:
        out = ["## 3. Descobertas Técnicas Detalhadas", ""]
        if not self.findings:
            return "\n".join(out + ["Nenhum achado registrado.", ""])

        cob = self.cobertura_por_modulo()
        if cob["universo"] and cob["declarada"]:
            out += ["### Achados por módulo", "",
                    "| Módulo | Crítica | Alta | Média | Baixa | Total | Situação |",
                    "|---|:---:|:---:|:---:|:---:|:---:|---|"]
            for mid in cob["universo"]:
                itens = cob["com_achado"].get(mid, [])
                cont = {s: sum(1 for f in itens if f.get("severity") == s)
                        for s in ("critical", "high", "medium", "low")}
                if mid in cob["nao_avaliados"]:
                    situacao = f"**não avaliado** — {cob['nao_avaliados'][mid]}"
                elif not itens:
                    situacao = "avaliado, nenhum achado"
                else:
                    situacao = "avaliado"
                nome = (self.modulos.get(mid) or {}).get("name", mid)
                out.append(f"| {nome} (`{mid}`) | {cont['critical'] or '—'} | {cont['high'] or '—'} | "
                           f"{cont['medium'] or '—'} | {cont['low'] or '—'} | {len(itens) or '—'} | {situacao} |")
            if cob["sem_modulo"]:
                out.append(f"| _sem módulo declarado_ | | | | | {len(cob['sem_modulo'])} | "
                           "não contam para a cobertura de módulo nenhum |")
            out += ["", "Módulo **avaliado sem achado** e módulo **não avaliado** são coisas "
                    "diferentes, e a diferença é o que separa uma avaliação de uma amostra.", ""]

        for categoria, itens in self.por_categoria().items():
            out += [f"### {self.cat.nome_owasp(categoria)}", ""]
            for f in itens:
                out += [f"#### `{f['id']}` {f['title']}", "",
                        f"**Severidade:** {ROTULO_SEVERIDADE.get(f['severity'], f['severity'])} · "
                        f"**Explorabilidade:** {f.get('exploitability','?')}/5 · "
                        f"**Impacto técnico:** {f.get('technicalImpact','?')}/5 · "
                        f"**Confiança:** {f.get('confidence','—')}", ""]

                out += ["**O que um atacante consegue fazer**", "", f.get("attackerCan", "—"), ""]

                out += ["**Evidência técnica**", ""]
                for ev in f.get("evidence", []):
                    simbolo = f" ({ev['symbol']})" if ev.get("symbol") else ""
                    origem = f" · {ev['derivedFrom']}" if ev.get("derivedFrom") else ""
                    out += [f"- `{ev['file']}:{ev['line']}`{simbolo}{origem}", "",
                            "  ```", f"  {ev.get('excerpt','')}", "  ```"]
                out.append("")

                if f.get("dataFlow"):
                    out += ["**Caminho do dado**", ""]
                    for passo in f["dataFlow"]:
                        marca = {"source": "entrada", "propagation": "propaga", "sanitizer": "sanitiza", "sink": "SINK"}.get(passo["kind"], passo["kind"])
                        ev = passo.get("source") or {}
                        ref = f" — `{ev.get('file')}:{ev.get('line')}`" if ev.get("file") else ""
                        out.append(f"1. *{marca}* — {passo['step']}{ref}")
                    out.append("")

                refs = []
                for c in f.get("asvs", []):
                    r = self.cat.requisito(c)
                    refs.append(f"- **ASVS {r.id}** (L{r.nivel}) — {r.texto}" if r
                                else f"- **ASVS {c}** — *não encontrado no catálogo {self.cat.versao}*")
                if f.get("cwe"):
                    refs.append(f"- {', '.join(f['cwe'])}")
                out += ["**Referência normativa**", ""] + refs + [""]

                if f.get("relatedFlow"):
                    out += [f"**Fluxo relacionado:** `{f['relatedFlow']}` — ver a documentação de engenharia reversa do fluxo.", ""]
                if f.get("notes"):
                    out += [f"> {f['notes']}", ""]

        if self.supply and self.supply.get("notAssessable") and not self.supply.get("advisories"):
            out += ["", f"**{len(self.supply['notAssessable'])} dependência(s) sem versão fixada** — "
                    "a faixa não permite afirmar nada sobre vulnerabilidade conhecida. Ausência de "
                    "aviso aqui é ausência de resposta, não ausência de risco.", ""]
        if self.supply and self.supply.get("advisories"):
            out += [f"### {self.cat.nome_owasp('A03:2025')} — dependências", "",
                    f"Base consultada: {self.supply.get('database','?')}. "
                    f"{self.supply.get('dependencies',0)} dependências inventariadas em "
                    f"{len(self.supply.get('manifests',[]))} manifesto(s).", "",
                    "| Severidade | Pacote | Versão | Aviso | Corrigido em |", "|---|---|---|---|---|"]
            for a in sorted(self.supply["advisories"], key=lambda x: ORDEM_SEVERIDADE.get(x["severity"], 9)):
                out.append(f"| {ROTULO_SEVERIDADE.get(a['severity'], a['severity'])} | `{a['package']}` | {a['version']} | {a['id']} | {a.get('fixedIn') or '—'} |")
            out += ["", "> Ausência de aviso não é ausência de risco: a base local é semente, não feed mantido.", ""]
        return "\n".join(out)

    def secao_matriz(self) -> str:
        out = ["## 4. Matriz de Decisão", "",
               "Ordenada por **Explorabilidade × Impacto Técnico**. O topo é o que se corrige primeiro.", "",
               "| # | Falha | Explorabilidade | Impacto Técnico | Produto | Impacto no Negócio | Severidade |",
               "|---|---|:---:|:---:|:---:|---|---|"]
        ordenados = sorted(self.findings,
                           key=lambda f: (-(f.get("exploitability", 0) * f.get("technicalImpact", 0)),
                                          ORDEM_SEVERIDADE.get(f.get("severity", "info"), 9)))
        for i, f in enumerate(ordenados, 1):
            e, t = f.get("exploitability", 0), f.get("technicalImpact", 0)
            out.append(f"| {i} | `{f['id']}` {f['title']} | {e} | {t} | **{e*t}** | "
                       f"{f.get('businessImpact','—').capitalize()} | {ROTULO_SEVERIDADE.get(f['severity'], f['severity'])} |")
        out += ["", "Explorabilidade: 1 = exige acesso privilegiado e condições raras; 5 = anônimo, remoto, "
                "com ferramenta pronta. Impacto técnico: 1 = informação marginal; 5 = execução de código "
                "ou comprometimento do ativo.", ""]
        return "\n".join(out)

    def secao_recomendacoes(self) -> str:
        out = ["## 5. Recomendações Estratégicas", ""]
        if len(self.recs) < 3:
            out += [f"> **Relatório incompleto:** {len(self.recs)} recomendação(ões) — o mínimo é 3, "
                    "de naturezas diferentes (correção, perímetro, detecção).", ""]
        for r in self.recs:
            trata = ""
            if r.get("addresses"):
                trata = " · trata " + ", ".join(f"`{a}`" for a in r["addresses"])
            esforco = r["effort"].capitalize()
            if r.get("effortEstimate"):
                esforco += f" ({r['effortEstimate']})"
            out += [f"### {r['id']} — {ROTULO_KIND.get(r['kind'], r['kind'])}{trata}", "",
                    f"- **Ação:** {r['action']}",
                    f"- **Efetividade:** {r['effectiveness'].capitalize()}",
                    f"- **Esforço:** {esforco}",
                    f"- **Trade-off:** {r['tradeoff']}", ""]
        return "\n".join(out)

    def secao_escopo(self) -> str:
        out = ["## 6. Escopo e Limitações", "",
               f"- **Alvo:** {self.target.get('kind','?')} · exposição {self.target.get('exposure','?')}",
               f"- **Método:** {', '.join(self.prov.get('method', []))}",
               f"- **Analisado em:** {self.prov.get('analyzedAt','?')}"
               + (f" · commit `{self.prov['commit']}`" if self.prov.get("commit") else ""),
               f"- **Arquivos examinados:** {len(self.prov.get('filesExamined', []))}"]
        if self.prov.get("limitations"):
            out += ["", "**Limitações:**", ""] + [f"- {l}" for l in self.prov["limitations"]]
        cob = self.cobertura_por_modulo()
        if cob["universo"] and not cob["declarada"]:
            out += ["", f"- **Cobertura por módulo:** não registrada. O projeto tem "
                    f"{len(cob['universo'])} módulo(s) em `modules.json`, mas esta avaliação não "
                    "amarrou os achados a eles — não é possível dizer quanto do sistema foi olhado. "
                    "Reavaliar em `findingsVersion` 1.1 resolve."]
        faltantes = [m for m in cob["universo"] if m not in cob["avaliados"]] if cob["declarada"] else []
        if faltantes:
            out += ["", f"**Módulos não avaliados ({len(faltantes)} de {len(cob['universo'])}):**", ""]
            for mid in faltantes:
                nome = (self.modulos.get(mid) or {}).get("name", mid)
                motivo = cob["nao_avaliados"].get(mid, "não declarado — a rodada terminou sem passar por ele")
                out.append(f"- **{nome}** (`{mid}`) — {motivo}")
        if self.prov.get("notAssessed"):
            out += ["", "**Não avaliado nesta rodada:**", ""] + [f"- {n}" for n in self.prov["notAssessed"]]
        out += ["", "Cobertura parcial não é cobertura total: o score reflete apenas o que foi examinado.", ""]
        return "\n".join(out)

    # ------------------------------------------------------------------ montagem

    def render(self) -> str:
        proj = self.doc.get("project", {})
        cab = [f"# Relatório de Postura de Segurança — {proj.get('name', proj.get('slug','?'))}", "",
               f"*Gerado em {date.today().isoformat()} · {self.cat.descricao()}*", "",
               "> Este relatório mapeia fraquezas e recomenda correções. Ele **não** contém "
               "prova de conceito armada nem instrução de exploração — a evidência é o suficiente "
               "para localizar e corrigir a falha.", "", "---", ""]
        partes = [self.secao_dashboard(), self.secao_mapa(), self.secao_achados(),
                  self.secao_matriz(), self.secao_recomendacoes(), self.secao_escopo()]
        return "\n".join(cab) + "\n---\n\n".join(partes)


def validar(doc: dict, cat: Catalogo, modulos: dict | None = None,
            parte: bool = False) -> list[str]:
    """`parte=True` valida um FRAGMENTO: o mesmo schema, sem exigir os campos que só o
    documento fundido tem (alvo, recomendações, procedência da rodada).

    Existe para que cada analista confira o próprio trabalho antes de devolver. Sem isso,
    um código ASVS inexistente só apareceria na fusão, sem dizer de quem era o fragmento.
    """
    problemas = []
    modulos = modulos or {}
    try:
        import jsonschema
        esquema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        if parte:
            esquema = dict(esquema, required=[])
        for err in sorted(jsonschema.Draft202012Validator(esquema).iter_errors(doc), key=lambda e: list(e.path)):
            loc = "/".join(str(p) for p in err.path) or "(raiz)"
            problemas.append(f"schema @ {loc}: {err.message}")
    except ImportError:
        problemas.append("jsonschema ausente: pip install -r requirements.txt")
    problemas.extend(cat.validar_achados(doc))
    ids = [f.get("id") for f in doc.get("findings", [])]
    for dup in {i for i in ids if ids.count(i) > 1}:
        problemas.append(f"id de achado duplicado: {dup}")

    if modulos:
        # Módulo inexistente manda quem corrige procurar no lugar errado — mesmo dano de
        # uma âncora errada, e por isso é erro, não aviso.
        for f in doc.get("findings", []):
            if f.get("module") and f["module"] not in modulos:
                problemas.append(f"achado {f.get('id')}: módulo {f['module']!r} não existe no modules.json")
        prov = doc.get("provenance", {})
        for mid in prov.get("modulesAssessed", []):
            if mid not in modulos:
                problemas.append(f"provenance.modulesAssessed cita {mid!r}, ausente do modules.json")
        for n in prov.get("modulesNotAssessed", []):
            if n.get("id") not in modulos:
                problemas.append(f"provenance.modulesNotAssessed cita {n.get('id')!r}, ausente do modules.json")
        declarados = set(prov.get("modulesAssessed", [])) | {n.get("id") for n in prov.get("modulesNotAssessed", [])}
        declarados |= {f["module"] for f in doc.get("findings", []) if f.get("module")}
        faltando = sorted(set(modulos) - declarados)
        if faltando and doc.get("findingsVersion") == "1.1":
            problemas.append(
                f"{len(faltando)} módulo(s) sem situação declarada ({', '.join(faltando[:6])}"
                + (", ..." if len(faltando) > 6 else "")
                + ") — cada módulo precisa estar em modulesAssessed ou em modulesNotAssessed com motivo")
    return problemas


def main() -> int:
    ap = argparse.ArgumentParser(description="Gera o relatório de postura de segurança.")
    ap.add_argument("findings", help="JSON de achados")
    ap.add_argument("-o", "--saida", help="arquivo de saída (padrão: stdout)")
    ap.add_argument("--catalogo", help="catálogo ASVS alternativo")
    ap.add_argument("--validar-apenas", action="store_true")
    ap.add_argument("--parte", action="store_true",
                    help="valida um fragmento (parts/*.json), sem exigir os campos do documento fundido")
    args = ap.parse_args()

    try:
        doc = json.loads(pathlib.Path(args.findings).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1

    cat = Catalogo(args.catalogo)
    modulos = mapa_de_modulos(pathlib.Path(args.findings))
    problemas = validar(doc, cat, modulos, parte=args.parte)
    if problemas:
        print(f"[ERRO] {args.findings}", file=sys.stderr)
        for p in problemas:
            print(f"  {p}", file=sys.stderr)
        print(f"\n{len(problemas)} problema(s) — relatório não gerado.", file=sys.stderr)
        return 1
    if args.parte and not args.validar_apenas:
        print("--parte só faz sentido com --validar-apenas: fragmento não vira relatório",
              file=sys.stderr)
        return 1
    if args.validar_apenas:
        extra = ""
        if modulos:
            cob = ReportGenerator(doc, cat, modulos).cobertura_por_modulo()
            dentro = [m for m in cob["avaliados"] if m in cob["universo"]]
            extra = f", {len(dentro)} de {len(cob['universo'])} módulo(s) avaliado(s)"
        print(f"[OK] {args.findings}: {len(doc.get('findings', []))} achado(s), "
              f"{len(doc.get('recommendations', []))} recomendação(ões){extra}.")
        return 0

    texto = ReportGenerator(doc, cat, modulos).render()
    if args.saida:
        pathlib.Path(args.saida).write_text(texto, encoding="utf-8")
        print(f"relatório gravado em {args.saida} ({len(texto.splitlines())} linhas)")
    else:
        print(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
