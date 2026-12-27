#!/bin/sh
# Local preview only. The Tenon entry point never accepts a user-supplied path.
set -eu
umask 077
[ "$#" = 1 ] || { echo '用法: sh local.sh recording.wav' >&2; exit 2; }
case "$1" in
    *.[Ww][Aa][Vv]) media=audio/wav ;;
    *.[Mm]4[Aa]|*.[Mm][Pp]4) media=audio/mp4 ;;
    *) echo '仅支持 WAV、M4A、MP4' >&2; exit 2 ;;
esac
[ -f "$1" ] && [ "$(stat -Lc %s -- "$1")" -le 134217728 ] || exit 2
exec 3<"$1"
cd "$(dirname "$0")"
export TENON_MODULE_CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/soundlog-preview"
mkdir -p "$TENON_MODULE_CACHE"
./launch --prewarm 3<&-
python="$TENON_MODULE_CACHE/venv/bin/python"
result=$("$python" -IB modules/extract/speech.py "$media" <&3) || { echo '录音解码或转写失败' >&2; exit 1; }
printf '%s' "$result" | "$python" -IB -m json.tool --no-ensure-ascii
