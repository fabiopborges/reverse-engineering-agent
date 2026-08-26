#!/usr/bin/env python3
"""Triagem estática de artefatos compilados — multiplataforma (Windows, Linux, macOS).

Uso:
    python triage.py <arquivo|diretorio> [...] [--strings N] [--json]

Não executa o artefato. Não depende de `file`, `strings`, `readelf`, `objdump`:
formatos são identificados e parseados com a biblioteca padrão do Python, de modo
que a saída é idêntica nos três sistemas operacionais.

Formatos reconhecidos: ELF, PE/COFF (incl. .NET), Mach-O (incl. fat), ZIP
(jar/war/apk/aar/asar-zip), .pyc, WebAssembly, Java .class, ar/lib estático.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import struct
import sys
import zipfile

MAX_READ = 256 * 1024 * 1024  # não carregar artefatos gigantes inteiros na memória

# --------------------------------------------------------------------------- util

def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def u(data: bytes, off: int, fmt: str):
    """Lê struct em offset com verificação de limite; devolve None se estourar."""
    size = struct.calcsize(fmt)
    if off < 0 or off + size > len(data):
        return None
    return struct.unpack_from(fmt, data, off)


def cstr(data: bytes, off: int, limit: int = 512) -> str:
    end = data.find(b"\x00", off, off + limit)
    if end == -1:
        end = min(off + limit, len(data))
    return data[off:end].decode("utf-8", "replace")


# ----------------------------------------------------------------- identificação

def detect(data: bytes, path: pathlib.Path) -> str:
    if data[:4] == b"\x7fELF":
        return "elf"
    if data[:2] == b"MZ":
        off = u(data, 0x3C, "<I")
        if off and off[0] + 4 <= len(data) and data[off[0]:off[0] + 4] == b"PE\x00\x00":
            return "pe"
        return "mz"
    if data[:4] in (b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe"):
        return "macho"
    if data[:4] in (b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):
        # colisão histórica: Java .class também é CAFEBABE
        nfat = u(data, 4, ">I")
        return "macho-fat" if (nfat and nfat[0] < 32) else "class"
    if data[:4] == b"PK\x03\x04":
        return "zip"
    if data[:4] == b"\x00asm":
        return "wasm"
    if data[:8] == b"!<arch>\n":
        return "ar"
    if path.suffix.lower() == ".pyc" or data[2:4] == b"\r\n":
        if len(data) >= 16 and data[2:4] == b"\r\n":
            return "pyc"
    return "desconhecido"


# ------------------------------------------------------------------------- ELF

ELF_MACHINE = {0x03: "x86", 0x28: "ARM", 0x3E: "x86-64", 0xB7: "AArch64", 0xF3: "RISC-V",
               0x02: "SPARC", 0x14: "PowerPC", 0x15: "PowerPC64", 0x08: "MIPS"}
ELF_TYPE = {1: "relocatable", 2: "executable", 3: "shared object (PIE/lib)", 4: "core"}


def parse_elf(data: bytes) -> dict:
    out: dict = {"formato": "ELF"}
    is64 = data[4] == 2
    little = data[5] == 1
    end = "<" if little else ">"
    out["classe"] = "64-bit" if is64 else "32-bit"
    hdr = u(data, 16, end + "HHI")
    if not hdr:
        return out
    e_type, e_machine, _ = hdr
    out["tipo"] = ELF_TYPE.get(e_type, f"0x{e_type:x}")
    out["arquitetura"] = ELF_MACHINE.get(e_machine, f"0x{e_machine:x}")

    # e_shoff, e_flags, e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx
    if is64:
        h = u(data, 0x28, end + "QIHHHHHH")
        sh_fmt = end + "IIQQQQIIQQ"
    else:
        h = u(data, 0x20, end + "IIHHHHHH")
        sh_fmt = end + "IIIIIIIIII"
    if not h:
        return out
    e_shoff, e_shentsize, e_shnum, e_shstrndx = h[0], h[5], h[6], h[7]
    name_off, off_off, size_off = 0, 4, 5

    sections = []
    for i in range(min(e_shnum, 512)):
        s = u(data, e_shoff + i * e_shentsize, sh_fmt)
        if not s:
            break
        sections.append(s)
    if not sections or e_shstrndx >= len(sections):
        return out
    shstr = sections[e_shstrndx][off_off]
    named = {}
    for s in sections:
        named[cstr(data, shstr + s[name_off], 64)] = s

    out["stripped"] = ".symtab" not in named
    out["debug_info"] = any(n.startswith(".debug") for n in named)
    out["secoes"] = sorted(n for n in named if n)[:40]

    # DT_NEEDED / DT_SONAME
    needed, soname = [], None
    dyn, dynstr = named.get(".dynamic"), named.get(".dynstr")
    if dyn and dynstr:
        strtab, dyn_off, dyn_size = dynstr[off_off], dyn[off_off], dyn[size_off]
        step = 16 if is64 else 8
        ent = end + ("Qq" if is64 else "Ii")
        for k in range(dyn_size // step):
            e = u(data, dyn_off + k * step, ent)
            if not e or e[0] == 0:
                break
            if e[0] == 1:
                needed.append(cstr(data, strtab + e[1], 256))
            elif e[0] == 14:
                soname = cstr(data, strtab + e[1], 256)
    out["dependencias"] = needed
    if soname:
        out["soname"] = soname

    # símbolos dinâmicos definidos (exports)
    dynsym = named.get(".dynsym")
    if dynsym and dynstr:
        strtab = dynstr[off_off]
        sym_off, sym_size = dynsym[off_off], dynsym[size_off]
        step = 24 if is64 else 16
        exports = []
        for k in range(min(sym_size // step, 4000)):
            base = sym_off + k * step
            if is64:
                s = u(data, base, end + "IBBHQQ")
                if not s:
                    break
                nm, shndx = s[0], s[3]
            else:
                s = u(data, base, end + "IIIBBH")
                if not s:
                    break
                nm, shndx = s[0], s[5]
            if nm and shndx != 0:
                name = cstr(data, strtab + nm, 256)
                if name:
                    exports.append(name)
        out["exports"] = exports
    return out


# -------------------------------------------------------------------------- PE

PE_MACHINE = {0x014C: "x86", 0x8664: "x86-64", 0x01C0: "ARM", 0xAA64: "ARM64", 0x0200: "IA64"}
PE_SUBSYSTEM = {1: "native/driver", 2: "GUI Windows", 3: "console Windows", 9: "Windows CE",
                10: "EFI application", 16: "boot application"}


def parse_pe(data: bytes) -> dict:
    out: dict = {"formato": "PE/COFF"}
    pe_off = u(data, 0x3C, "<I")[0]
    coff = u(data, pe_off + 4, "<HHIIIHH")
    if not coff:
        return out
    machine, nsections, timestamp, _, _, opt_size, characteristics = coff
    out["arquitetura"] = PE_MACHINE.get(machine, f"0x{machine:04x}")
    out["tipo"] = "DLL" if characteristics & 0x2000 else "executável"
    out["timestamp_build"] = timestamp
    opt_off = pe_off + 24
    magic = u(data, opt_off, "<H")
    if not magic:
        return out
    pe32plus = magic[0] == 0x20B
    out["classe"] = "64-bit" if pe32plus else "32-bit"
    sub = u(data, opt_off + 68, "<H")   # Subsystem: offset 68 em PE32 e PE32+
    if sub:
        out["subsistema"] = PE_SUBSYSTEM.get(sub[0], f"0x{sub[0]:x}")

    dd_off = opt_off + (0x70 if pe32plus else 0x60)  # início do DataDirectory
    def datadir(idx):
        d = u(data, dd_off + idx * 8, "<II")
        return d if d else (0, 0)

    # tabela de seções → mapa RVA -> offset
    sec_off = opt_off + opt_size
    secs = []
    for i in range(min(nsections, 96)):
        s = u(data, sec_off + i * 40, "<8sIIII12xH2x")
        if not s:
            break
        secs.append({"nome": s[0].rstrip(b"\x00").decode("ascii", "replace"),
                     "vsize": s[1], "vaddr": s[2], "rawsize": s[3], "rawoff": s[4]})
    out["secoes"] = [s["nome"] for s in secs]

    def rva2off(rva: int):
        for s in secs:
            if s["vaddr"] <= rva < s["vaddr"] + max(s["vsize"], s["rawsize"]):
                return s["rawoff"] + (rva - s["vaddr"])
        return None

    # .NET?
    clr_rva, clr_size = datadir(14)
    out["dotnet"] = bool(clr_rva and clr_size)

    # imports (DLLs e algumas funções)
    imports: dict[str, list[str]] = {}
    imp_rva, _ = datadir(1)
    off = rva2off(imp_rva) if imp_rva else None
    if off is not None:
        for i in range(200):
            d = u(data, off + i * 20, "<IIIII")
            if not d or not any(d):
                break
            oft, _, _, name_rva, first_thunk = d
            noff = rva2off(name_rva)
            if noff is None:
                break
            dll = cstr(data, noff, 128)
            funcs: list[str] = []
            thunk = rva2off(oft or first_thunk)
            if thunk is not None:
                step = 8 if pe32plus else 4
                fmt = "<Q" if pe32plus else "<I"
                for k in range(200):
                    t = u(data, thunk + k * step, fmt)
                    if not t or t[0] == 0:
                        break
                    val = t[0]
                    high = 1 << (63 if pe32plus else 31)
                    if val & high:
                        funcs.append(f"#{val & 0xFFFF}")  # import por ordinal
                    else:
                        fo = rva2off(val)
                        if fo is not None:
                            funcs.append(cstr(data, fo + 2, 128))
            imports[dll] = funcs
    out["imports"] = imports

    # exports
    exports: list[str] = []
    exp_rva, _ = datadir(0)
    eoff = rva2off(exp_rva) if exp_rva else None
    if eoff is not None:
        e = u(data, eoff, "<IIHHIIIIIII")
        if e:
            n_names, names_rva = e[7], e[9]
            noff = rva2off(names_rva)
            if noff is not None:
                for k in range(min(n_names, 2000)):
                    p = u(data, noff + k * 4, "<I")
                    if not p:
                        break
                    so = rva2off(p[0])
                    if so is not None:
                        exports.append(cstr(data, so, 256))
    out["exports"] = exports
    out["assinado"] = bool(datadir(4)[0])
    return out


# ----------------------------------------------------------------------- Mach-O

MACHO_CPU = {7: "x86", 0x01000007: "x86-64", 12: "ARM", 0x0100000C: "ARM64", 18: "PowerPC"}
MACHO_FILETYPE = {1: "object", 2: "executable", 6: "dylib", 8: "bundle", 10: "dSYM"}


def parse_macho(data: bytes, base: int = 0) -> dict:
    out: dict = {"formato": "Mach-O"}
    magic = data[base:base + 4]
    is64 = magic in (b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe")
    end = "<" if magic in (b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe") else ">"
    h = u(data, base + 4, end + "IIIII")
    if not h:
        return out
    cputype, _, filetype, ncmds, _ = h
    out["classe"] = "64-bit" if is64 else "32-bit"
    out["arquitetura"] = MACHO_CPU.get(cputype, f"0x{cputype:x}")
    out["tipo"] = MACHO_FILETYPE.get(filetype, str(filetype))
    off = base + (32 if is64 else 28)
    dylibs, has_symtab = [], False
    for _ in range(min(ncmds, 1000)):
        c = u(data, off, end + "II")
        if not c:
            break
        cmd, cmdsize = c
        if cmd in (0x0C, 0x0D, 0x8000001F):  # LC_LOAD_DYLIB / LC_ID_DYLIB / LC_REEXPORT
            noff = u(data, off + 8, end + "I")
            if noff:
                dylibs.append(cstr(data, off + noff[0], 256))
        elif cmd == 0x02:  # LC_SYMTAB
            has_symtab = True
        if cmdsize <= 0:
            break
        off += cmdsize
    out["dependencias"] = dylibs
    out["stripped"] = not has_symtab
    return out


def parse_macho_fat(data: bytes) -> dict:
    nfat = u(data, 4, ">I")[0]
    arch = []
    for i in range(min(nfat, 16)):
        a = u(data, 8 + i * 20, ">IIIII")
        if not a:
            break
        sub = parse_macho(data, a[2])
        sub["arquitetura"] = MACHO_CPU.get(a[0], f"0x{a[0]:x}")
        arch.append(sub)
    return {"formato": "Mach-O universal (fat)", "arquiteturas": arch}


# ------------------------------------------------------------------ ZIP / class

TEXTISH = (".yml", ".yaml", ".properties", ".xml", ".json", ".env", ".conf", ".ini",
           ".txt", ".mf", ".sql", ".graphql", ".proto", ".cfg", ".toml")


def parse_zip(path: pathlib.Path) -> dict:
    """Além do inventário, descomprime configs e .class em memória: strings dentro de um
    ZIP estão comprimidas e ficariam invisíveis a uma varredura do arquivo bruto."""
    out: dict = {"formato": "ZIP (jar/war/apk/aar/…)"}
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            out["entradas"] = len(names)
            out["amostra"] = names[:30]
            out["classes"] = sum(1 for n in names if n.endswith(".class"))
            out["dex"] = sum(1 for n in names if n.endswith(".dex"))
            out["libs_nativas"] = [n for n in names if n.endswith((".so", ".dll", ".dylib"))][:20]
            if "META-INF/MANIFEST.MF" in names:
                out["manifest"] = z.read("META-INF/MANIFEST.MF").decode("utf-8", "replace")[:800]
            if "AndroidManifest.xml" in names:
                out["android"] = True
            boot = [n for n in names if n.startswith("BOOT-INF/lib/")]
            if boot:
                out["spring_boot_libs"] = len(boot)

            budget, extra, classes_lidas = 8 * 1024 * 1024, bytearray(), 0
            for zi in z.infolist():
                if zi.is_dir() or zi.file_size > budget:
                    continue
                low = zi.filename.lower()
                is_class = low.endswith(".class") and classes_lidas < 300
                if not (low.endswith(TEXTISH) or is_class):
                    continue
                try:
                    blob = z.read(zi)
                except (RuntimeError, zipfile.BadZipFile, OSError):
                    continue  # entrada protegida por senha ou corrompida
                extra += blob + b"\x00"
                budget -= len(blob)
                classes_lidas += is_class
                if budget <= 0:
                    out["aviso_zip"] = "limite de 8 MB descomprimidos atingido; varredura parcial"
                    break
            out["_bytes_extra"] = bytes(extra)
    except zipfile.BadZipFile as exc:
        out["erro"] = str(exc)
    return out


def parse_class(data: bytes) -> dict:
    minor, major = struct.unpack_from(">HH", data, 4)
    jdk = {45: "1.1", 46: "1.2", 47: "1.3", 48: "1.4", 49: "5", 50: "6", 51: "7", 52: "8",
           53: "9", 54: "10", 55: "11", 56: "12", 57: "13", 58: "14", 59: "15", 60: "16",
           61: "17", 62: "18", 63: "19", 64: "20", 65: "21", 66: "22", 67: "23", 68: "24"}
    return {"formato": "Java .class", "major": major, "minor": minor,
            "compilado_para": f"Java {jdk.get(major, '?')}"}


PYC_MAGIC = {3379: "3.8", 3413: "3.9", 3425: "3.10", 3495: "3.11", 3531: "3.12", 3571: "3.13",
             3394: "3.8", 3439: "3.10", 3379: "3.8"}


def parse_pyc(data: bytes) -> dict:
    magic = struct.unpack_from("<H", data, 0)[0]
    return {"formato": "Python bytecode (.pyc)", "magic": magic,
            "python": PYC_MAGIC.get(magic, "desconhecida (ver importlib._bootstrap_external)")}


WASM_SECTIONS = {0: "custom", 1: "type", 2: "import", 3: "function", 4: "table", 5: "memory",
                 6: "global", 7: "export", 8: "start", 9: "element", 10: "code", 11: "data"}


def _leb(data: bytes, off: int):
    val = shift = 0
    while off < len(data):
        b = data[off]
        off += 1
        val |= (b & 0x7F) << shift
        if not b & 0x80:
            return val, off
        shift += 7
    return val, off


def parse_wasm(data: bytes) -> dict:
    out: dict = {"formato": "WebAssembly", "versao": struct.unpack_from("<I", data, 4)[0]}
    off, secs, imports, exports = 8, [], [], []
    while off < len(data):
        sid = data[off]
        size, off = _leb(data, off + 1)
        secs.append(WASM_SECTIONS.get(sid, str(sid)))
        body_end = off + size
        if sid == 2:  # imports
            count, p = _leb(data, off)
            for _ in range(min(count, 200)):
                mlen, p = _leb(data, p)
                mod = data[p:p + mlen].decode("utf-8", "replace"); p += mlen
                nlen, p = _leb(data, p)
                nm = data[p:p + nlen].decode("utf-8", "replace"); p += nlen
                imports.append(f"{mod}.{nm}")
                kind = data[p] if p < len(data) else 0; p += 1
                _, p = _leb(data, p)
                if kind in (1, 2):
                    _, p = _leb(data, p)
                    _, p = _leb(data, p)
        elif sid == 7:  # exports
            count, p = _leb(data, off)
            for _ in range(min(count, 200)):
                nlen, p = _leb(data, p)
                exports.append(data[p:p + nlen].decode("utf-8", "replace")); p += nlen
                p += 1
                _, p = _leb(data, p)
        off = body_end
        if size <= 0:
            break
    out["secoes"] = secs
    out["imports"] = imports
    out["exports"] = exports
    return out


# --------------------------------------------------------------------- strings

# protocolos/URIs: podem aparecer em qualquer caixa
BOUNDARY_CI = re.compile(
    r"https?://[^\s\"'<>]{4,}|jdbc:[^\s\"']+|mongodb(\+srv)?://[^\s\"']+|amqps?://[^\s\"']+|"
    r"redis://[^\s\"']+|postgres(ql)?://[^\s\"']+|s3://[^\s\"']+|kafka://[^\s\"']+",
    re.IGNORECASE)
# SQL e rotas: case-sensitive, senão prosa comum ("update the", "select or") vira ruído
BOUNDARY_CS = re.compile(
    r"\b(SELECT\s+[\w\"`\[\]\.\*,\s]{2,60}?\s+FROM|INSERT\s+INTO|UPDATE\s+[\w\"`\[\]\.]{2,40}\s+SET|"
    r"DELETE\s+FROM|CREATE\s+TABLE)\s*[\w\"`\[\]\.]*|"
    r"/api/[\w/{}\-\.]+|/v\d/[\w/{}\-\.]+")
ENVLIKE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*_(?:KEY|TOKEN|SECRET|URL|URI|HOST|PASSWORD|DSN|ENDPOINT|BUCKET)\b")
PACKERS = re.compile(r"UPX!|ProGuard|R8 |ConfuserEx|PyInstaller|Themida|VMProtect|Enigma Protector|"
                     r"py2exe|Nuitka|Electron|dotnet-runtime|obfuscator", re.IGNORECASE)


def extract_strings(data: bytes, minlen: int = 6):
    """ASCII + UTF-16LE (comum em binários Windows)."""
    ascii_re = re.compile(rb"[\x20-\x7e]{%d,}" % minlen)
    utf16_re = re.compile((rb"(?:[\x20-\x7e]\x00){%d,}" % minlen))
    out = [m.group().decode("ascii", "replace") for m in ascii_re.finditer(data)]
    out += [m.group().decode("utf-16-le", "replace") for m in utf16_re.finditer(data)]
    return out


def string_signals(strings: list[str], limit: int) -> dict:
    fronteiras, envs, packers = set(), set(), set()
    for s in strings:
        for rx in (BOUNDARY_CI, BOUNDARY_CS):
            for m in rx.finditer(s):
                fronteiras.add(" ".join(m.group().split())[:160])
        for m in ENVLIKE.finditer(s):
            envs.add(m.group())
        for m in PACKERS.finditer(s):
            packers.add(m.group())
    return {"fronteiras": sorted(fronteiras)[:limit],
            "variaveis_ambiente": sorted(envs)[:20],
            "empacotamento_ofuscacao": sorted(packers)}


# ---------------------------------------------------------------------- relatório

def analyze(path: pathlib.Path, limit: int) -> dict:
    info: dict = {"artefato": str(path), "tamanho_bytes": path.stat().st_size,
                  "sha256": sha256(path)}
    with path.open("rb") as fh:
        data = fh.read(MAX_READ)
    if path.stat().st_size > MAX_READ:
        info["aviso"] = f"apenas os primeiros {MAX_READ // (1 << 20)} MB foram analisados"

    kind = detect(data, path)
    info["deteccao"] = kind
    try:
        if kind == "elf":
            info.update(parse_elf(data))
        elif kind == "pe":
            info.update(parse_pe(data))
        elif kind == "mz":
            info["formato"] = "MZ (DOS/16-bit ou stub sem cabeçalho PE)"
        elif kind == "macho":
            info.update(parse_macho(data))
        elif kind == "macho-fat":
            info.update(parse_macho_fat(data))
        elif kind == "zip":
            info.update(parse_zip(path))
        elif kind == "class":
            info.update(parse_class(data))
        elif kind == "pyc":
            info.update(parse_pyc(data))
        elif kind == "wasm":
            info.update(parse_wasm(data))
        elif kind == "ar":
            info["formato"] = "arquivo estático (ar/.a/.lib)"
        else:
            info["formato"] = "não identificado — apenas strings abaixo"
    except (struct.error, IndexError, ValueError, UnicodeDecodeError) as exc:
        info["erro_parse"] = f"{type(exc).__name__}: {exc} (o artefato pode estar truncado ou protegido)"

    extra = info.pop("_bytes_extra", b"")
    strings = extract_strings(data) + (extract_strings(extra) if extra else [])
    info.update(string_signals(strings, limit))
    return info


def render(info: dict) -> str:
    L = ["=" * 62, f"ARTEFATO: {info['artefato']}",
         f"tamanho : {info['tamanho_bytes']} bytes",
         f"sha256  : {info['sha256']}",
         f"formato : {info.get('formato', info['deteccao'])}"]
    for key in ("classe", "arquitetura", "tipo", "subsistema", "compilado_para", "python",
                "versao", "soname", "timestamp_build"):
        if key in info:
            L.append(f"{key:<8}: {info[key]}")
    for key, label in (("stripped", "stripped"), ("dotnet", ".NET"), ("assinado", "assinatura Authenticode"),
                       ("debug_info", "info de debug"), ("android", "AndroidManifest")):
        if key in info:
            L.append(f"{label:<8}: {'sim' if info[key] else 'não'}")
    if info.get("aviso"):
        L.append(f"AVISO   : {info['aviso']}")
    if info.get("erro_parse"):
        L.append(f"ERRO    : {info['erro_parse']}")

    if info.get("dependencias"):
        L.append("-- dependências dinâmicas --")
        L += [f"  {d}" for d in info["dependencias"][:30]]
    if isinstance(info.get("imports"), dict) and info["imports"]:
        L.append("-- imports (DLL → funções) --")
        for dll, funcs in list(info["imports"].items())[:25]:
            amostra = ", ".join(funcs[:6]) + (" …" if len(funcs) > 6 else "")
            L.append(f"  {dll} ({len(funcs)}): {amostra}")
    elif isinstance(info.get("imports"), list) and info["imports"]:
        L.append("-- imports --")
        L += [f"  {i}" for i in info["imports"][:30]]
    if info.get("exports"):
        L.append(f"-- símbolos exportados ({len(info['exports'])}, top 40) --")
        L += [f"  {e}" for e in info["exports"][:40]]
    if info.get("secoes"):
        L.append("-- seções --")
        L.append("  " + ", ".join(info["secoes"]))
    for key, label in (("entradas", "entradas no arquivo"), ("classes", "arquivos .class"),
                       ("dex", "arquivos .dex"), ("spring_boot_libs", "libs BOOT-INF/lib")):
        if info.get(key):
            L.append(f"{label}: {info[key]}")
    if info.get("libs_nativas"):
        L.append("-- bibliotecas nativas embutidas --")
        L += [f"  {n}" for n in info["libs_nativas"]]
    if info.get("amostra"):
        L.append("-- conteúdo (amostra) --")
        L += [f"  {n}" for n in info["amostra"]]
    if info.get("manifest"):
        L.append("-- META-INF/MANIFEST.MF --")
        L += [f"  {ln}" for ln in info["manifest"].splitlines()[:15] if ln.strip()]

    L.append("-- fronteiras externas nas strings (URLs, SQL, brokers) --")
    L += [f"  {s}" for s in info["fronteiras"]] or ["  (nenhuma)"]
    if info["variaveis_ambiente"]:
        L.append("-- nomes que parecem configuração/credencial (NÃO transcreva valores) --")
        L += [f"  {s}" for s in info["variaveis_ambiente"]]
    L.append("-- indícios de empacotamento/ofuscação --")
    L += [f"  {s}" for s in info["empacotamento_ofuscacao"]] or ["  (nenhum)"]
    return "\n".join(L) + "\n"


BINARY_SUFFIXES = {".jar", ".war", ".ear", ".apk", ".aar", ".class", ".dll", ".exe", ".so",
                   ".dylib", ".pyc", ".wasm", ".a", ".lib", ".node", ".bin", ".elf", ".sys", ".ocx"}


def collect(paths: list[str]) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for raw in paths:
        p = pathlib.Path(raw)
        if p.is_dir():
            out += sorted(f for f in p.rglob("*")
                          if f.is_file() and (f.suffix.lower() in BINARY_SUFFIXES or not f.suffix))
        elif p.is_file():
            out.append(p)
        else:
            print(f"ignorado (não encontrado): {p}", file=sys.stderr)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Triagem estática de binários (multiplataforma).")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--strings", type=int, default=40, help="máximo de fronteiras exibidas")
    ap.add_argument("--json", action="store_true", help="saída estruturada")
    args = ap.parse_args()

    files = collect(args.paths)
    if not files:
        print("nenhum artefato para analisar", file=sys.stderr)
        return 1
    results = []
    for f in files[:200]:
        try:
            info = analyze(f, args.strings)
        except OSError as exc:
            print(f"[ERRO] {f}: {exc}", file=sys.stderr)
            continue
        results.append(info)
        if not args.json:
            print(render(info))
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
