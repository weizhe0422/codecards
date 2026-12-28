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
    archive="$tmp/CodeCards-2.8.1-Ubuntu.zip"
    if [ -f "$here/CodeCards-2.8.1-Ubuntu.zip" ]; then
        archive="$here/CodeCards-2.8.1-Ubuntu.zip"
    else
        (cd "$here" && sha256sum -c SHA256SUMS.txt)
        cat "$here"/CodeCards-2.8.1-Ubuntu.zip.[0-9][0-9][0-9] > "$archive"
    fi
    echo "dfe3e2acc70d826c88a13ff5ba4ea0d07e0610d2a5cfc04bf10cc5e03392be25  $archive" | sha256sum -c -
    # First ZIP member is stored verbatim. No unzip or system Python required.
    bundle=$tmp/runtime.tar.gz
    head -c 41337469 "$archive" | tail -c 41337425 > "$bundle"
fi
echo "5687586925f79a5f99cfa04413a382c89dfaaf8e984994a12c322873f02e9604  $bundle" | sha256sum -c -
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
