#!/bin/sh
# CodeCards Studio 4.2.0
set -eu
(
    umask 077
    folder=$(mktemp -d)
    trap 'rm -rf "$folder"' EXIT
    trap 'exit 130' INT TERM HUP
    case "$(uname -s)-$(uname -m)" in
        Darwin-arm64|Darwin-x86_64)
            file=CodeCards-4.2.0-Mac.zip; sha='18596411bcb36c8004e163452d8e804c663d82555fa2f92eaaf346389b839b4a'
            python3 -I -c 'import sys,sqlite3,ssl,zlib;sys.exit(0 if sys.version_info >= (3,9) else "需要 Python 3.9 以上")'
            command -v git >/dev/null
            set -- python3 -I "$folder/$file"
            ;;
        Linux-x86_64)
            file=CodeCards-4.2.0-Ubuntu.zip; sha='6f17fc60a7f873a7bf63a1262026edbafb7cbaffb737dfc97a49770c433461b2'
            cat >"$folder/install.sh" <<'UBUNTU_INSTALL'
#!/bin/sh
# Run from an extracted Ubuntu ZIP, the Git main offline/ directory, or the web bootstrap.
set -eu
umask 077
[ "$(uname -sm)" = 'Linux x86_64' ] || { echo '需要 Ubuntu x86-64。' >&2; exit 1; }
base=$HOME/.local/share/codecards
mkdir -p "$base"
tmp=$(mktemp -d "$base/.bootstrap.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT TERM HUP
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if [ -f "$here/runtime.tar.gz" ] && [ -f "$here/__main__.py" ]; then
    archive=$here
    bundle=$here/runtime.tar.gz
else
    archive="$tmp/CodeCards-4.2.0-Ubuntu.zip"
    if [ -f "$here/CodeCards-4.2.0-Ubuntu.zip" ]; then
        archive="$here/CodeCards-4.2.0-Ubuntu.zip"
    else
        (cd "$here" && sha256sum -c SHA256SUMS.txt)
        cat "$here"/CodeCards-4.2.0-Ubuntu.zip.[0-9][0-9][0-9] > "$archive"
    fi
    echo "6f17fc60a7f873a7bf63a1262026edbafb7cbaffb737dfc97a49770c433461b2  $archive" | sha256sum -c -
    # First ZIP member is stored verbatim. No unzip or system Python required.
    bundle=$tmp/runtime.tar.gz
    head -c 80313834 "$archive" | tail -c 80313790 > "$bundle"
fi
echo "2115b81ab64889c1ed45ba49fd25e5114ac87c032747d2403cee5b09632535a5  $bundle" | sha256sum -c -
mkdir "$tmp/runtime"
tar -xzf "$bundle" -C "$tmp/runtime"
rt="$tmp/runtime"
# Local --no-local clones invoke this Git builtin through its dashed name.
printf '%s\n' '#!/bin/sh' 'exec git upload-pack "$@"' > "$rt/git/exec/git-upload-pack"
chmod 700 "$rt/git/exec/git-upload-pack"
cat > "$rt/env.sh" <<'CODECARDS_ENV'
export PATH="$rt/bin:$PATH"
export LD_LIBRARY_PATH="$rt/extra"
if [ -z "${SSL_CERT_FILE:-}" ]; then
    if [ -s /etc/ssl/certs/ca-certificates.crt ]; then
        SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
    else
        SSL_CERT_FILE="$rt/git/ca-certificates.crt"
    fi
    export SSL_CERT_FILE
fi
export GIT_SSL_CAINFO="${GIT_SSL_CAINFO:-$SSL_CERT_FILE}"
CODECARDS_ENV
. "$rt/env.sh"
"$rt/bin/python3" -IB -X utf8 "$archive" "$@"
UBUNTU_INSTALL
            set -- sh "$folder/install.sh"
            ;;
        *) echo '需要 macOS 或 Ubuntu x86-64' >&2; exit 1 ;;
    esac
    echo "CodeCards · $file"
    curl -fSL --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 20 --max-time 1800 -o "$folder/$file" "https://github.com/weizhe0422/codecards/releases/download/v4.2.0/$file"
    if [ "$(uname -s)" = Darwin ]; then
        (cd "$folder" && echo "$sha  $file" | shasum -a 256 -c -)
    fi
    if [ -t 1 ] && ( : </dev/tty ) 2>/dev/null; then
        "$@" </dev/tty
    else
        "$@" --no-setup </dev/null
    fi
)
