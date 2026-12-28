#!/bin/bash
# Build host only. Pull a pinned standalone CPython and collect distribution
# binaries in a disposable Jammy build container. No system changes on target.
set -euo pipefail
mkdir -p vendor
dest=$(mktemp -d)
trap 'sudo chown -R "$(id -u):$(id -g)" "$dest" 2>/dev/null || true; rm -rf "$dest"' EXIT
url=https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz
curl -fsSL --retry 3 "$url" -o "$dest/python.tar.gz"
echo "482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad  $dest/python.tar.gz" | sha256sum -c -
mkdir "$dest/runtime"
tar xzf "$dest/python.tar.gz" --strip-components=1 -C "$dest/runtime"
echo "$url" > "$dest/runtime/python-origin.txt"
docker run --rm -i -v "$dest:/out" ubuntu:22.04 bash -se <<'BUILD'
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
sed -i 's|http://|https://|g' /etc/apt/sources.list
if ! test -s /etc/ssl/certs/ca-certificates.crt; then
    sed -i 's|https://|http://|g' /etc/apt/sources.list
fi
apt-get -qq update
apt-get -qq install --no-install-recommends -y git openssh-client ca-certificates libseccomp2 libstdc++6 libgomp1 >/dev/null
cd /out/runtime
mkdir -p git/{bin,lib,exec,licenses} extra
cp /usr/bin/{git,ssh} git/bin/
cp /usr/lib/git-core/git-remote-http git/exec/
ln -s git-remote-http git/exec/git-remote-https
cp -a /usr/share/git-core/templates git/
cp /etc/ssl/certs/ca-certificates.crt git/
for tool in git ssh; do
cat > "bin/$tool" <<'WRAP'
#!/bin/sh
set -eu
r=$(CDPATH='' cd -- "$(dirname "$0")/../git" && pwd)
export GIT_EXEC_PATH="$r/exec" GIT_TEMPLATE_DIR="$r/templates"
export LD_LIBRARY_PATH="$r/lib"
exec "$r/bin/$(basename "$0")" "$@"
WRAP
chmod 755 "bin/$tool"
done
ldd git/bin/{git,ssh} git/exec/git-remote-http | awk '/ => \// {print $3}' | sort -u > /tmp/files
for p in $(cat /tmp/files); do
  case "$(basename "$p")" in libc.so.*|libm.so.*|libresolv.so.*|libpthread.so.*|libdl.so.*|librt.so.*|libutil.so.*) continue;; esac
  cp -L "$p" git/lib/
done
cp -L /usr/lib/x86_64-linux-gnu/{libseccomp.so.2,libstdc++.so.6,libgcc_s.so.1,libgomp.so.1} extra/
# Keep Ubuntu package versions and notices with the corresponding binaries.
dpkg-query -W -f='${binary:Package}\t${Version}\t${source:Package}\n' > git/packages.tsv
for p in /usr/share/doc/*/copyright; do
  cp -L "$p" "git/licenses/$(basename "$(dirname "$p")").txt"
done
cp -r /usr/share/common-licenses git/licenses/
cp /etc/apt/sources.list git/sources.list
grep '^deb ' /etc/apt/sources.list | sed 's/^deb /deb-src /' >/etc/apt/sources.list.d/src.list
apt-get -qq update
mkdir /out/sources
cd /out/sources
apt-get source --download-only git >/dev/null
tar czf /out/git-source.tar.gz .
cd /out/runtime
find . -xtype l -print | head -15
bin/python3 -IB -c 'import sqlite3,ssl,ctypes,bz2,lzma,zlib;print(sqlite3.sqlite_version, ssl.OPENSSL_VERSION);sqlite3.connect(":memory:").execute("create virtual table demo using fts5(content)")'
bin/git --version
bin/ssh -V
BUILD
cp "$dest/git-source.tar.gz" vendor/
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$dest/runtime" -cf - . | gzip -n >vendor/runtime.tar.gz
ls -lh vendor/*.tar.gz
