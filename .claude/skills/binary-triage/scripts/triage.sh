#!/usr/bin/env bash
# Triagem estática de um artefato compilado. Não executa o binário.
# Uso: triage.sh <arquivo> [...]
set -uo pipefail

have() { command -v "$1" >/dev/null 2>&1; }

report_one() {
  local f="$1"
  echo "=============================================================="
  echo "ARTEFATO: $f"
  echo "tamanho : $(stat -c%s "$f" 2>/dev/null || stat -f%z "$f") bytes"
  have sha256sum && echo "sha256  : $(sha256sum "$f" | cut -d' ' -f1)"
  have file && echo "tipo    : $(file -b "$f")"

  case "$f" in
    *.jar|*.war|*.ear|*.apk|*.aar|*.zip)
      echo "-- conteúdo (top 30) --"; have unzip && unzip -l "$f" | head -35
      have unzip && unzip -p "$f" META-INF/MANIFEST.MF 2>/dev/null | head -20
      ;;
    *.class)
      have javap && { echo "-- javap --"; javap -p "$f" | head -40; } ;;
    *.pyc)
      echo "-- pyc: use decompyle3/pycdc (ver toolchain.md) --" ;;
    *.wasm)
      have wasm-objdump && wasm-objdump -x "$f" | head -40 ;;
  esac

  if have readelf && readelf -h "$f" >/dev/null 2>&1; then
    echo "-- dependências dinâmicas --"; readelf -d "$f" 2>/dev/null | grep NEEDED
    echo "-- símbolos exportados (top 40) --"
    (nm -C --defined-only "$f" 2>/dev/null || nm -D -C "$f" 2>/dev/null) | head -40
  fi
  if have objdump && objdump -p "$f" 2>/dev/null | grep -qi "DLL Name"; then
    echo "-- imports PE --"; objdump -p "$f" | grep -i "DLL Name"
  fi

  # Atenção: strings podem conter segredos. Não copie credenciais para a documentação.
  echo "-- strings de fronteira (URLs, SQL, filas, env) --"
  strings -n 6 "$f" 2>/dev/null \
    | grep -Ei 'https?://|jdbc:|mongodb:|amqp:|redis://|kafka|SELECT .+ FROM|INSERT INTO|/api/' \
    | sort -u | head -30
  strings -n 6 "$f" 2>/dev/null \
    | grep -E '\b[A-Z][A-Z0-9]*(_[A-Z0-9]+)*_(KEY|TOKEN|SECRET|URL|URI|HOST|PASSWORD|DSN|ENDPOINT)\b' \
    | sort -u | head -15

  echo "-- indícios de empacotamento/ofuscação --"
  strings -n 4 "$f" 2>/dev/null | grep -Eio 'UPX!|ProGuard|ConfuserEx|PyInstaller|Themida|VMProtect' | sort -u | head
  echo
}

[ $# -ge 1 ] || { echo "uso: $0 <arquivo> [...]" >&2; exit 2; }
for f in "$@"; do [ -f "$f" ] && report_one "$f" || echo "ignorado (não é arquivo): $f"; done
