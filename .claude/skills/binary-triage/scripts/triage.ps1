<#
.SYNOPSIS
    Triagem estática de artefatos compilados no Windows, sem dependências externas.

.DESCRIPTION
    Equivalente nativo de triage.sh para máquinas Windows sem Python. Não executa o
    artefato: apenas lê bytes. Para análise mais profunda (ELF/Mach-O completos, exports,
    wasm, imports com nomes de função), prefira o script multiplataforma:
        python .claude\skills\binary-triage\scripts\triage.py <artefato>

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File triage.ps1 .\app.dll
    .\triage.ps1 .\build\ -Strings 60
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0, ValueFromRemainingArguments = $true)]
    [string[]] $Path,
    [int] $Strings = 40
)

$ErrorActionPreference = 'Continue'

$BinaryExt = @('.exe', '.dll', '.sys', '.ocx', '.node', '.jar', '.war', '.apk', '.aar',
               '.class', '.so', '.dylib', '.pyc', '.wasm', '.lib', '.a', '.bin')

function Get-Artifacts {
    param([string[]] $Paths)
    $out = @()
    foreach ($p in $Paths) {
        if (Test-Path -LiteralPath $p -PathType Container) {
            $out += Get-ChildItem -LiteralPath $p -Recurse -File |
                    Where-Object { $BinaryExt -contains $_.Extension.ToLower() }
        }
        elseif (Test-Path -LiteralPath $p -PathType Leaf) { $out += Get-Item -LiteralPath $p }
        else { Write-Warning "ignorado (não encontrado): $p" }
    }
    return $out
}

function Get-Kind {
    param([byte[]] $B, [System.IO.FileInfo] $File)
    if ($B.Length -lt 8) { return 'vazio/truncado' }
    if ($B[0] -eq 0x7F -and $B[1] -eq 0x45 -and $B[2] -eq 0x4C -and $B[3] -eq 0x46) { return 'elf' }
    if ($B[0] -eq 0x4D -and $B[1] -eq 0x5A) { return 'pe' }
    if ($B[0] -eq 0x50 -and $B[1] -eq 0x4B) { return 'zip' }
    if ($B[0] -eq 0x00 -and $B[1] -eq 0x61 -and $B[2] -eq 0x73 -and $B[3] -eq 0x6D) { return 'wasm' }
    if ($B[0] -eq 0xCA -and $B[1] -eq 0xFE -and $B[2] -eq 0xBA -and $B[3] -eq 0xBE) { return 'class-ou-macho-fat' }
    if ($B[0] -eq 0xCF -or $B[0] -eq 0xCE) { if ($B[1] -eq 0xFA -and $B[2] -eq 0xED) { return 'macho' } }
    if ($File.Extension -ieq '.pyc') { return 'pyc' }
    return 'desconhecido'
}

function Show-PE {
    param([byte[]] $B)
    $machines   = @{ 0x014C = 'x86'; 0x8664 = 'x86-64'; 0x01C0 = 'ARM'; 0xAA64 = 'ARM64' }
    $subsystems = @{ 1 = 'native/driver'; 2 = 'GUI Windows'; 3 = 'console Windows'; 10 = 'EFI'; 16 = 'boot' }

    $peOff = [BitConverter]::ToInt32($B, 0x3C)
    if ($peOff -le 0 -or $peOff + 24 -ge $B.Length) { Write-Host "  (cabeçalho PE inválido — stub MZ apenas)"; return }
    if (-not ($B[$peOff] -eq 0x50 -and $B[$peOff + 1] -eq 0x45)) { Write-Host "  (sem assinatura PE)"; return }

    $machine  = [BitConverter]::ToUInt16($B, $peOff + 4)
    $nSect    = [BitConverter]::ToUInt16($B, $peOff + 6)
    $tstamp   = [BitConverter]::ToUInt32($B, $peOff + 8)
    $optSize  = [BitConverter]::ToUInt16($B, $peOff + 20)
    $chars    = [BitConverter]::ToUInt16($B, $peOff + 22)
    $optOff   = $peOff + 24
    $magic    = [BitConverter]::ToUInt16($B, $optOff)
    $pe32plus = ($magic -eq 0x20B)

    $arch = if ($machines.ContainsKey([int]$machine)) { $machines[[int]$machine] } else { "0x{0:X4}" -f $machine }
    $sub  = [BitConverter]::ToUInt16($B, $optOff + 68)   # Subsystem: offset 68 em PE32 e PE32+
    $subN = if ($subsystems.ContainsKey([int]$sub)) { $subsystems[[int]$sub] } else { "0x{0:X}" -f $sub }

    Write-Host ("  classe     : " + $(if ($pe32plus) { '64-bit' } else { '32-bit' }))
    Write-Host "  arquitetura: $arch"
    Write-Host ("  tipo       : " + $(if ($chars -band 0x2000) { 'DLL' } else { 'executável' }))
    Write-Host "  subsistema : $subN"
    Write-Host ("  build (UTC): " + ([DateTimeOffset]::FromUnixTimeSeconds($tstamp).UtcDateTime))

    $ddOff = $optOff + $(if ($pe32plus) { 0x70 } else { 0x60 })
    function DD([int] $i) { @([BitConverter]::ToUInt32($B, $ddOff + $i * 8), [BitConverter]::ToUInt32($B, $ddOff + $i * 8 + 4)) }
    $clr = DD 14
    Write-Host ("  .NET       : " + $(if ($clr[0] -gt 0) { 'sim (assembly gerenciado — use ilspycmd)' } else { 'não' }))

    # tabela de seções e mapa RVA -> offset
    $secOff = $optOff + $optSize
    $secs = @()
    for ($i = 0; $i -lt [Math]::Min($nSect, 96); $i++) {
        $o = $secOff + $i * 40
        if ($o + 40 -gt $B.Length) { break }
        $secs += [pscustomobject]@{
            Nome    = ([Text.Encoding]::ASCII.GetString($B, $o, 8)).Trim([char]0)
            VSize   = [BitConverter]::ToUInt32($B, $o + 8)
            VAddr   = [BitConverter]::ToUInt32($B, $o + 12)
            RawSize = [BitConverter]::ToUInt32($B, $o + 16)
            RawOff  = [BitConverter]::ToUInt32($B, $o + 20)
        }
    }
    Write-Host ("  seções     : " + (($secs | ForEach-Object { $_.Nome }) -join ', '))

    $rva2off = {
        param([uint32] $rva)
        foreach ($s in $secs) {
            $span = [Math]::Max($s.VSize, $s.RawSize)
            if ($rva -ge $s.VAddr -and $rva -lt ($s.VAddr + $span)) { return [int]($s.RawOff + ($rva - $s.VAddr)) }
        }
        return -1
    }
    $readCStr = {
        param([int] $off)
        if ($off -lt 0 -or $off -ge $B.Length) { return '' }
        $end = $off
        while ($end -lt $B.Length -and $B[$end] -ne 0 -and ($end - $off) -lt 256) { $end++ }
        [Text.Encoding]::ASCII.GetString($B, $off, $end - $off)
    }

    try {
        $imp = DD 1
        $o = & $rva2off $imp[0]
        if ($o -ge 0) {
            Write-Host "  -- imports (DLLs) --"
            for ($i = 0; $i -lt 200; $i++) {
                $e = $o + $i * 20
                if ($e + 20 -gt $B.Length) { break }
                $nameRva = [BitConverter]::ToUInt32($B, $e + 12)
                if ($nameRva -eq 0) { break }
                $n = & $readCStr (& $rva2off $nameRva)
                if ($n) { Write-Host "    $n" }
            }
        }
    } catch { Write-Host "  (falha ao ler imports: $($_.Exception.Message))" }

    try {
        $exp = DD 0
        $eo = & $rva2off $exp[0]
        if ($eo -ge 0) {
            $nNames   = [BitConverter]::ToUInt32($B, $eo + 24)
            $namesRva = [BitConverter]::ToUInt32($B, $eo + 32)
            $no = & $rva2off $namesRva
            if ($no -ge 0 -and $nNames -gt 0) {
                Write-Host "  -- símbolos exportados ($nNames, top 40) --"
                for ($k = 0; $k -lt [Math]::Min($nNames, 40); $k++) {
                    $p = [BitConverter]::ToUInt32($B, $no + $k * 4)
                    $n = & $readCStr (& $rva2off $p)
                    if ($n) { Write-Host "    $n" }
                }
            }
        }
    } catch { Write-Host "  (falha ao ler exports: $($_.Exception.Message))" }
}

function Show-Zip {
    param([System.IO.FileInfo] $File)
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem -ErrorAction Stop
        $zip = [IO.Compression.ZipFile]::OpenRead($File.FullName)
        try {
            $names = $zip.Entries | ForEach-Object { $_.FullName }
            Write-Host "  entradas   : $($names.Count)"
            Write-Host "  .class     : $(($names | Where-Object { $_ -like '*.class' }).Count)"
            Write-Host "  .dex       : $(($names | Where-Object { $_ -like '*.dex' }).Count)"
            Write-Host "  -- conteúdo (amostra) --"
            $names | Select-Object -First 25 | ForEach-Object { Write-Host "    $_" }
            $mf = $zip.Entries | Where-Object { $_.FullName -eq 'META-INF/MANIFEST.MF' } | Select-Object -First 1
            if ($mf) {
                Write-Host "  -- META-INF/MANIFEST.MF --"
                $sr = New-Object IO.StreamReader($mf.Open())
                try { ($sr.ReadToEnd() -split "`n" | Select-Object -First 12) | ForEach-Object { if ($_.Trim()) { Write-Host "    $($_.Trim())" } } }
                finally { $sr.Dispose() }
            }
            # configs comprimidas: invisíveis a uma varredura do arquivo bruto
            $texto = New-Object Text.StringBuilder
            foreach ($e in $zip.Entries) {
                if ($e.Length -gt 2MB) { continue }
                if ($e.FullName -notmatch '\.(yml|yaml|properties|xml|json|env|conf|ini|sql|toml)$') { continue }
                $sr = New-Object IO.StreamReader($e.Open())
                try { [void]$texto.AppendLine($sr.ReadToEnd()) } finally { $sr.Dispose() }
                if ($texto.Length -gt 4MB) { break }
            }
            return $texto.ToString()
        } finally { $zip.Dispose() }
    } catch { Write-Host "  (falha ao abrir o ZIP: $($_.Exception.Message))" }
    return ''
}

function Get-Strings {
    param([byte[]] $B, [string] $Extra = '', [int] $MinLen = 6)
    $ascii = [Text.Encoding]::ASCII.GetString($B)
    $utf16 = [Text.Encoding]::Unicode.GetString($B)
    $bag   = "$ascii`n$utf16`n$Extra"

    $fronteiras = [ordered]@{}
    $rxCI = 'https?://[^\s"''<>]{4,}|jdbc:[^\s"'']+|mongodb(\+srv)?://[^\s"'']+|amqps?://[^\s"'']+|redis://[^\s"'']+|postgres(ql)?://[^\s"'']+|s3://[^\s"'']+'
    foreach ($m in [regex]::Matches($bag, $rxCI, 'IgnoreCase')) { $fronteiras[$m.Value.Trim()] = $true }
    $rxCS = '\b(SELECT\s+[\w"`\[\]\.\*,\s]{2,60}?\s+FROM|INSERT\s+INTO|UPDATE\s+[\w\[\]\.]{2,40}\s+SET|DELETE\s+FROM|CREATE\s+TABLE)\s*[\w\[\]\.]*|/api/[\w/{}\-\.]+'
    foreach ($m in [regex]::Matches($bag, $rxCS)) { $fronteiras[($m.Value -replace '\s+', ' ').Trim()] = $true }

    Write-Host "  -- fronteiras externas nas strings (URLs, SQL, brokers) --"
    if ($fronteiras.Count -eq 0) { Write-Host "    (nenhuma)" }
    else { $fronteiras.Keys | Select-Object -First $Strings | ForEach-Object { Write-Host "    $_" } }

    $envs = [ordered]@{}
    foreach ($m in [regex]::Matches($bag, '\b[A-Z][A-Z0-9]*(_[A-Z0-9]+)*_(KEY|TOKEN|SECRET|URL|URI|HOST|PASSWORD|DSN|ENDPOINT|BUCKET)\b')) { $envs[$m.Value] = $true }
    if ($envs.Count -gt 0) {
        Write-Host "  -- nomes de configuração/credencial (NÃO transcreva valores) --"
        $envs.Keys | Select-Object -First 20 | ForEach-Object { Write-Host "    $_" }
    }

    $packers = [ordered]@{}
    foreach ($m in [regex]::Matches($bag, 'UPX!|ProGuard|ConfuserEx|PyInstaller|Themida|VMProtect|py2exe|Nuitka|Electron|obfuscator', 'IgnoreCase')) { $packers[$m.Value] = $true }
    Write-Host "  -- indícios de empacotamento/ofuscação --"
    if ($packers.Count -eq 0) { Write-Host "    (nenhum)" } else { $packers.Keys | ForEach-Object { Write-Host "    $_" } }
}

# ------------------------------------------------------------------ execução

$artifacts = Get-Artifacts -Paths $Path
if (-not $artifacts) { Write-Error "nenhum artefato para analisar"; exit 1 }

foreach ($f in $artifacts) {
    Write-Host ('=' * 62)
    Write-Host "ARTEFATO: $($f.FullName)"
    Write-Host "tamanho : $($f.Length) bytes"
    Write-Host "sha256  : $((Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower())"

    $cap = 64MB
    $bytes = if ($f.Length -gt $cap) {
        Write-Host "AVISO   : apenas os primeiros 64 MB foram lidos"
        $fs = [IO.File]::OpenRead($f.FullName)
        try { $buf = New-Object byte[] $cap; [void]$fs.Read($buf, 0, $cap); $buf } finally { $fs.Dispose() }
    } else {
        [IO.File]::ReadAllBytes($f.FullName)
    }

    $kind = Get-Kind -B $bytes -File $f
    Write-Host "formato : $kind"

    $extra = ''
    switch ($kind) {
        'pe'  { Show-PE  -B $bytes
                try {
                    $sig = Get-AuthenticodeSignature -LiteralPath $f.FullName
                    Write-Host "  assinatura : $($sig.Status)$(if ($sig.SignerCertificate) { ' — ' + $sig.SignerCertificate.Subject })"
                } catch { }
              }
        'zip' { $extra = Show-Zip -File $f }
        'elf' { Write-Host "  (ELF em host Windows: use triage.py para dependências e símbolos)" }
        'macho' { Write-Host "  (Mach-O: use triage.py para dependências e símbolos)" }
        'pyc' { Write-Host "  (bytecode Python: descompile com pycdc/decompyle3)" }
    }

    Get-Strings -B $bytes -Extra $extra
    Write-Host ''
}

Write-Host "-- ferramentas de descompilação disponíveis nesta máquina --"
foreach ($t in @('python', 'java', 'ilspycmd', 'dumpbin', 'dotnet', 'jadx', 'r2', 'strings')) {
    $c = Get-Command $t -ErrorAction SilentlyContinue
    if ($c) { Write-Host "  ok      : $t  ($($c.Source))" } else { Write-Host "  ausente : $t" }
}
