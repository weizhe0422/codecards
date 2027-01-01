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
    archive="$tmp/CodeCards-6.1.0-Ubuntu.zip"
    if [ -f "$here/CodeCards-6.1.0-Ubuntu.zip" ]; then
        archive="$here/CodeCards-6.1.0-Ubuntu.zip"
    else
        (cd "$here" && sha256sum -c SHA256SUMS.txt)
        cat "$here"/CodeCards-6.1.0-Ubuntu.zip.[0-9][0-9][0-9] > "$archive"
    fi
    echo "12db1db0a9664ed892ce1a1025dbde52255e13ea64d11f42937f01533330dccd  $archive" | sha256sum -c -
    # First ZIP member is stored verbatim. No unzip or system Python required.
    bundle=$tmp/runtime.tar.gz
    head -c 80325067 "$archive" | tail -c 80325023 > "$bundle"
fi
echo "24d1df373463d474432f2950e3ebc38093d55fd0d131e4187f3be5efd5a4e8e6  $bundle" | sha256sum -c -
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
