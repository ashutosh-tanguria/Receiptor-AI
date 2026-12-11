#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
local_ocr="$root/.local-tools/ocr/unpacked"
if [[ -x "$local_ocr/usr/bin/tesseract" ]]; then
  export LD_LIBRARY_PATH="$local_ocr/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  export TESSDATA_PREFIX="$local_ocr/usr/share/tesseract-ocr/5/tessdata"
  export PATH="$local_ocr/usr/bin:$PATH"
fi
exec "$@"
