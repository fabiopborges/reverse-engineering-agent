---
name: binary-triage
description: Análise estática de artefatos compilados — .jar/.class, .dll/.exe/.NET, .so/.dylib, ELF/PE/Mach-O, .pyc, .wasm, APK, firmware. Use ao encontrar binários sem código-fonte, ao precisar descompilar, extrair símbolos/strings/metadados, ou complementar fluxos com informação de artefatos compilados.
---

# Triagem de binários

Ordem invariável: **identificar → inventariar → descompilar (se possível) → mapear fluxo → declarar limites**.

## 0. Antes de tocar no artefato

**Autorização.** Só analise binários que o usuário tenha direito de analisar (código próprio,
software licenciado com engenharia reversa permitida, CTF, pesquisa de segurança autorizada,
interoperabilidade). Se a procedência for desconhecida ou o artefato parecer malware de
terceiros, **pergunte antes** de prosseguir.

**Segurança.** Análise é **estática por padrão**:
- Nunca execute o binário, nem "só para ver o `--help`", sem autorização explícita do usuário.
- Nunca rode instaladores, scripts embutidos ou `docker run` de imagem desconhecida.
- Nunca envie o artefato ou seus dados para serviços externos.
- Não modifique o artefato original; trabalhe sobre cópias em diretório temporário.

## 1. Identificação e inventário

Use o script de triagem — ele identifica o formato, calcula hash, extrai cabeçalhos,
dependências, símbolos e strings de fronteira **sem executar o artefato**:

```bash
# multiplataforma (Windows, Linux, macOS) — preferido, só precisa de Python 3.8+
python3 .claude/skills/binary-triage/scripts/triage.py <artefato|diretório> [--json]

# Unix, usando ferramentas do sistema (file, readelf, nm, strings)
bash .claude/skills/binary-triage/scripts/triage.sh <artefato>

# Windows sem Python (PowerShell nativo)
powershell -ExecutionPolicy Bypass -File .claude\skills\binary-triage\scripts\triage.ps1 <artefato>
```

`triage.py` não depende de `file`/`readelf`/`objdump`/`strings`: parseia ELF, PE (incl. .NET),
Mach-O (incl. fat), ZIP/JAR/APK, `.class`, `.pyc` e WebAssembly com a biblioteca padrão, e
descomprime configs e classes dentro de JAR/APK (strings comprimidas seriam invisíveis de outro
modo). Em repositório com Windows e Linux, é o único que dá saída idêntica nos dois.

Registre sempre: caminho, tamanho, hash, tipo, arquitetura, se está *stripped*, se está
ofuscado/empacotado (UPX, ProGuard, ConfuserEx) e se há símbolos de debug.

## 2. Descompilação por formato

Detalhe de ferramentas, flags e fallbacks: `references/toolchain.md`.

| Formato | Primeira escolha | Fallback |
|---|---|---|
| `.jar` / `.class` | `cfr`, `procyon`, `fernflower` | `javap -p -c` |
| `.apk` | `jadx -d out app.apk` | `apktool` + `dex2jar` |
| `.dll` / `.exe` (.NET) | `ilspycmd`, `dotnet-ildasm` | `monodis`, `strings` |
| ELF / PE / Mach-O nativo | `ghidra` (headless), `r2`/`rizin`, IDA se houver | `objdump -d`, `nm -D`, `readelf` |
| `.pyc` | `decompyle3`, `uncompyle6`, `pycdc` | `dis` do módulo `marshal` |
| `.wasm` | `wasm2wat`, `wasm-decompile` | `wasm-objdump -x` |
| Node/Electron `.asar` | `npx asar extract` | `strings` |
| Go compilado | `strings` + `go tool nm`; symbol names preservam pacote/func | `r2 aaa` |
| Rust compilado | `nm -C` (demangle), `r2` | `strings` |
| Firmware / imagem | `binwalk -e` | `strings`, `dd` manual |

No Windows, os equivalentes nativos são `dumpbin /imports /exports /headers`, `ilspycmd`,
`Get-AuthenticodeSignature` e o `strings` da Sysinternals; WSL dá acesso ao conjunto Unix
completo. Ver `references/toolchain.md`.

Sempre verifique a existência da ferramenta antes (`command -v cfr`) e degrade com elegância —
a ausência de uma ferramenta é uma **limitação a documentar**, não um motivo para inventar.

## 3. Quando não dá para descompilar

Extraia o máximo de sinal e seja explícito sobre o que é inferência:

```bash
strings -n 8 <artefato> | sort -u | head -200          # URLs, SQL, mensagens, caminhos
nm -D --defined-only <lib.so>                           # símbolos exportados
readelf -d <bin> | grep NEEDED                          # dependências dinâmicas
objdump -p <bin.exe> | grep -i "DLL Name"               # imports Windows
strings <bin> | grep -Ei 'https?://|jdbc:|amqp:|select .* from|/api/'
```

Sinais de fronteira (viram **atores** no spec): URLs, hosts, portas, strings SQL, nomes de
tópicos/filas, caminhos de arquivo, nomes de variáveis de ambiente, chamadas a `libcurl`,
`libssl`, `libpq`, `WS2_32.dll`, `kernel32!CreateProcess`.

## 4. Do binário para o spec

Fluxos derivados de binário seguem o mesmo `spec.json`, com marcações honestas:

- `provenance.method`: `["decompilation"]`, `["disassembly"]`, `["strings", "symbols"]`
- `source.derivedFrom`: `"decompiled"` | `"disassembled"` | `"inferred"`
- `source.file`: o artefato + endereço/símbolo (`libauth.so@0x4012f0`, `com/acme/Login.class:handle`)
- `provenance.confidence`: `"low"` quando baseado só em strings/símbolos
- `provenance.limitations`: o que não foi possível resolver e por quê
- `openQuestions`: toda hipótese não confirmada

Nunca apresente inferência de `strings` como fato observado.

## 5. Saída da triagem

Além dos specs, produza `docs/<projeto>/sequence/binarios.md` com: inventário (hash, tipo, tamanho),
ferramenta usada por artefato, o que foi recuperado, o que ficou opaco e o motivo
(stripped, ofuscado, ferramenta ausente, criptografado).
