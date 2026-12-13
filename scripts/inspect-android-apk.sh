#!/usr/bin/env bash
# Inspect an existing Android APK without changing credentials or publishing artifacts.
set -euo pipefail
if [[ $# -ne 1 || ! -f "$1" ]]; then
  echo "Usage: bash scripts/inspect-android-apk.sh /path/to/app.apk" >&2
  exit 2
fi
APK="$1"
if ! command -v apksigner >/dev/null 2>&1; then
  echo "apksigner not found. Install Android SDK Build Tools." >&2
  exit 2
fi
if ! command -v aapt >/dev/null 2>&1; then
  echo "aapt not found. Install Android SDK Build Tools." >&2
  exit 2
fi
echo "== APK package and version =="
aapt dump badging "$APK" | grep -m1 '^package:'
echo "== Verified signing certificate digests =="
apksigner verify --print-certs "$APK" | grep -E 'Signer #[0-9]+ certificate (SHA-1|SHA-256) digest:'
echo "== APK SHA-256 checksum =="
sha256sum "$APK"
echo "NOTE: This SHA-1 is valid only for this APK's signing certificate."
