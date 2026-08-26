---
description: Triagem e engenharia reversa estática de artefatos compilados (jar, dll, exe, so, pyc, wasm, apk)
argument-hint: <caminho do binário ou diretório>
---

Analise estaticamente: $ARGUMENTS

Antes de começar, confirme a autorização se a procedência do artefato não estiver clara.
**Não execute o binário** em nenhuma hipótese sem autorização explícita para aquela execução.

1. Triagem — `python3 .claude/skills/binary-triage/scripts/triage.py <artefato>`
   (multiplataforma; no Unix `triage.sh` também serve, no Windows sem Python use `triage.ps1`).
   Traz hash, formato, arquitetura, dependências, símbolos e strings de fronteira.
2. Descompile conforme o formato (`binary-triage/references/toolchain.md`), verificando com
   `command -v` antes. Trabalhe em diretório temporário.
3. Do que for recuperado, mapeie pontos de entrada e fluxos, marcando `derivedFrom`
   (`decompiled` / `disassembled` / `inferred`) e `confidence` honestos.
4. Gere `docs/<slug>/sequence/specs/*.spec.json` + `docs/<slug>/sequence/*.md` para os fluxos
   defensáveis — o slug é o do projeto ao qual o artefato pertence (kebab-case; se o binário for
   avulso, use o nome dele: `app-jar`, `libauth-so`).
5. Escreva `docs/<slug>/sequence/binarios.md`: inventário, ferramenta por artefato, o que foi
   recuperado, o que ficou opaco e por quê.
6. Regere os índices: `python3 .claude/skills/spec-json/scripts/index_projects.py`

Nunca transcreva credenciais encontradas — cite apenas o local.
