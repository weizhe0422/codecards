#!/bin/sh
# CodeCards Studio 5.0.0
set -eu
(
    umask 077
    folder=$(mktemp -d)
    trap 'rm -rf "$folder"' EXIT
    trap 'exit 130' INT TERM HUP
    case "$(uname -s)-$(uname -m)" in
        Darwin-arm64|Darwin-x86_64)
            file=CodeCards-5.0.0-Mac.zip; sha='@MacSHA@'
            python3 -I -c 'import sys,sqlite3,ssl,zlib;sys.exit(0 if sys.version_info >= (3,9) else "需要 Python 3.9 以上")'
            command -v git >/dev/null
            set -- python3 -I "$folder/$file"
            ;;
        Linux-x86_64)
            file=CodeCards-5.0.0-Ubuntu.zip; sha='@UbuntuSHA@'
            cat >"$folder/install.sh" <<'UBUNTU_INSTALL'
@BOOT@
UBUNTU_INSTALL
            set -- sh "$folder/install.sh"
            ;;
        *) echo '需要 macOS 或 Ubuntu x86-64' >&2; exit 1 ;;
    esac
    echo "CodeCards · $file"
    curl -fSL --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 20 --max-time 1800 -o "$folder/$file" "https://github.com/weizhe0422/codecards/releases/download/v5.0.0/$file"
    if [ "$(uname -s)" = Darwin ]; then
        (cd "$folder" && echo "$sha  $file" | shasum -a 256 -c -)
    fi
    if [ -t 1 ] && ( : </dev/tty ) 2>/dev/null; then
        "$@" </dev/tty
    else
        "$@" --no-setup </dev/null
    fi
)
