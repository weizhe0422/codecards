#!/bin/sh
# CodeCards Studio 2.7.1 · Mac / Ubuntu · no sudo, no pip
# Use a pinned digest. Never execute bytes from an incomplete download.
set -eu
(
    umask 077
    for tool in python3 git curl mktemp; do
        command -v "$tool" >/dev/null || { printf '缺少 %s，請先準備必要工具。\n' "$tool" >&2; exit 1; }
    done
    python3 -I -c 'import sys,sqlite3,ssl,zlib; sys.exit(0 if sys.version_info >= (3,9) else "需要 Python 3.9 以上")'
    folder=$(mktemp -d "${TMPDIR:-/tmp}/codecards.XXXXXXXX")
    trap 'rm -rf -- "$folder"' EXIT
    trap 'exit 130' INT TERM HUP
    case "$(uname -s)-$(uname -m)" in
        Darwin-arm64|Darwin-x86_64) file=CodeCards-2.7.1-Mac.zip; sha='68693dfd2fa06540dd1cb5250b87b51a77411766d14a0a6bccfd8c1d1bb65938' ;;
        Linux-x86_64) file=CodeCards-2.7.1-Ubuntu.zip; sha='07effab291e4ea5336e5e01df88c375be82a2a96cab72de16b1ade4404c502c1' ;;
        *) echo '需要 macOS 或 Ubuntu x86-64' >&2; exit 1 ;;
    esac
    url='https://github.com/weizhe0422/codecards/releases/download/v2.7.1'
    echo "CodeCards · $file"
    curl -fSL --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 20 --max-time 1800 -o "$folder/$file" "$url/$file"
    python3 -I - "$folder/$file" "$sha" <<'PY'
import hashlib,sys
h=hashlib.sha256()
with open(sys.argv[1],'rb') as f:
    for chunk in iter(lambda:f.read(1024*1024), b''):
        h.update(chunk)
if h.hexdigest()!=sys.argv[2]:
    sys.exit('SHA-256 不符，已停止安裝。請核對下載來源與版本。')
print('✓  SHA-256 驗證通過')
PY
    if [ -t 1 ] && ( : </dev/tty ) 2>/dev/null; then
        python3 -I "$folder/$file" </dev/tty
    else
        python3 -I "$folder/$file" --no-setup </dev/null
    fi
)
