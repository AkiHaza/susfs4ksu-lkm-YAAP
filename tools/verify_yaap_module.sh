#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
export LC_ALL=C

if [[ $# -ne 4 ]]; then
  echo "usage: $0 <module.ko> <vmlinux> <kernel.release> <.config>" >&2
  exit 2
fi

ko=$1
vmlinux=$2
kernel_release=$3
config=$4
nm_bin=${NM:-nm}
readelf_bin=${READELF:-readelf}
modinfo_bin=${MODINFO:-modinfo}

for path in "$ko" "$vmlinux" "$config"; do
  [[ -s "$path" ]] || { echo "missing or empty input: $path" >&2; exit 1; }
done

require_config() {
  grep -q "^CONFIG_${1}=y$" "$config" || {
    echo "CONFIG_$1=y is required for this YAAP SUSFS LKM" >&2
    exit 1
  }
}

for symbol in MODULES MODVERSIONS KALLSYMS KALLSYMS_ALL SECURITY_SELINUX; do
  require_config "$symbol"
done

for symbol in TRIM_UNUSED_KSYMS MODULE_SIG_ALL MODULE_SIG_FORCE; do
  if grep -q "^CONFIG_${symbol}=y$" "$config"; then
    echo "CONFIG_$symbol=y is incompatible with this unsigned kallsyms-resolved LKM" >&2
    exit 1
  fi
done

machine="$("$readelf_bin" -h "$ko" | sed -n 's/^[[:space:]]*Machine:[[:space:]]*//p')"
[[ "$machine" == AArch64 ]] || {
  echo "expected AArch64 module, got: ${machine:-unknown}" >&2
  exit 1
}

vermagic="$("$modinfo_bin" -F vermagic "$ko")"
case "$vermagic" in
  "$kernel_release"|"$kernel_release "*) ;;
  *) echo "vermagic mismatch: $vermagic (expected $kernel_release)" >&2; exit 1 ;;
esac

if ! "$readelf_bin" -SW "$ko" | grep -Eq '\] __versions[[:space:]]'; then
  echo "CONFIG_MODVERSIONS=y but the module has no __versions section" >&2
  exit 1
fi

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT
LC_ALL=C "$nm_bin" -u "$ko" | awk 'NF { print $NF }' | sort -u > "$tmpdir/undefined"
LC_ALL=C "$nm_bin" --defined-only "$vmlinux" | awk 'NF >= 3 { print $NF }' | sort -u > "$tmpdir/defined"
comm -23 "$tmpdir/undefined" "$tmpdir/defined" > "$tmpdir/missing"
if [[ -s "$tmpdir/missing" ]]; then
  echo "module imports symbols absent from YAAP vmlinux; kallsyms cannot resolve these:" >&2
  cat "$tmpdir/missing" >&2
  exit 1
fi

count=$(wc -l < "$tmpdir/undefined")
echo "verified AArch64 vermagic=$kernel_release; __versions present; all $count undefined symbols exist in vmlinux"
