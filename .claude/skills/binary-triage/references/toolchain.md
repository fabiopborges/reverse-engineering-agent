# Toolchain de descompilação — comandos práticos

Verifique disponibilidade antes de usar: `for t in cfr procyon jadx ilspycmd ghidra r2 objdump binwalk; do command -v $t >/dev/null && echo "ok: $t"; done`

## Java / JVM
```bash
unzip -l app.jar                       # inventário sem extrair
unzip -q app.jar -d /tmp/app && find /tmp/app -name '*.class' | head
javap -p -c -constants Classe.class    # sempre disponível com um JDK
java -jar cfr.jar app.jar --outputdir /tmp/src        # melhor qualidade geral
java -jar procyon-decompiler.jar app.jar -o /tmp/src
cat /tmp/app/META-INF/MANIFEST.MF      # Main-Class, versão, build
```
Spring Boot fat jar: código da aplicação em `BOOT-INF/classes`, dependências em `BOOT-INF/lib`.
Ofuscado por ProGuard: nomes `a.b.c` — foque em strings, chamadas a bibliotecas e recursos.

## Android
```bash
jadx -d /tmp/apk app.apk               # dex → Java + resources + AndroidManifest
aapt dump badging app.apk              # package, permissões, activity principal
```
`AndroidManifest.xml` lista os pontos de entrada (activities, services, receivers).

## .NET
```bash
ilspycmd -p -o /tmp/src Lib.dll        # projeto C# reconstruído
monodis --output=out.il Lib.dll
strings Lib.dll | grep -E 'System\.|Http|Sql'
```

## Nativo (ELF/PE/Mach-O)
```bash
file bin; readelf -h bin; readelf -d bin | grep NEEDED
nm -C --defined-only bin | head -50     # símbolos (vazio se stripped)
objdump -d --demangle bin | less
r2 -A -q -c 'afl' bin                   # lista de funções após análise
r2 -q -c 'iz; ii; il' bin               # strings, imports, libs
ghidra analyzeHeadless /tmp/proj P -import bin -postScript ExportFunctions.java
```
Go: `go tool nm bin | grep main.` revela funções da aplicação mesmo sem DWARF.
Rust: `nm -C` demangle; panics preservam caminho do arquivo-fonte nas strings.

## Python
```bash
python3 -c "import dis,marshal,importlib.util,sys;f=open(sys.argv[1],'rb');f.read(16);dis.dis(marshal.load(f))" mod.pyc
decompyle3 mod.pyc > mod.py            # CPython <= 3.8
pycdc mod.pyc                          # cobertura maior de versões
```
PyInstaller: `python3 pyinstxtractor.py app.exe` extrai os `.pyc` internos.

## WebAssembly / JS empacotado
```bash
wasm2wat mod.wasm -o mod.wat
wasm-objdump -x mod.wasm | head -50
npx source-map-explorer bundle.js      # se houver .map, o fonte original volta
npx asar extract app.asar /tmp/app     # Electron
```

## Firmware / containers
```bash
binwalk -e firmware.bin
docker save img:tag | tar -tv | head    # camadas sem executar a imagem
dive img:tag                            # se disponível
```

## Windows (sem WSL)

```powershell
Get-FileHash .\app.dll -Algorithm SHA256
dumpbin /headers /imports /exports .\app.dll     # Visual Studio Build Tools
Get-AuthenticodeSignature .\app.exe              # quem assinou, e se a assinatura é válida
ilspycmd -p -o C:\tmp\src .\Lib.dll              # dotnet tool install -g ilspycmd
dotnet-ildasm .\Lib.dll
strings64.exe -n 8 .\app.exe                     # Sysinternals
Expand-Archive .\app.jar -DestinationPath C:\tmp\jar
& "$env:JAVA_HOME\bin\javap.exe" -p -c .\Classe.class
```

Sem nenhuma dessas ferramentas, `triage.py` (Python puro) cobre identificação, cabeçalhos PE,
imports/exports, seções, .NET, inventário de ZIP e strings — e `triage.ps1` faz o mesmo em
PowerShell nativo, sem Python.

Ferramentas gráficas úteis quando o usuário puder rodá-las: PE-bear / PEview, Detect It Easy
(identifica packer), dnSpyEx (.NET), Ghidra, x64dbg (**apenas análise estática — não execute
o alvo sem autorização explícita**).

## WSL
`wsl --install` e todo o toolchain Unix acima fica disponível; monte o caminho Windows em
`/mnt/c/...`. Útil para `binwalk`, `radare2`, `objdump` e descompiladores empacotados para Linux.

## Regras
- Ferramenta ausente → documente a limitação; não invente o conteúdo.
- Descompilador com erro parcial → use o que saiu e marque `confidence: low`.
- Sempre grave a saída em diretório temporário fora do repositório do usuário.
