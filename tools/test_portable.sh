#!/bin/bash
# Run inside a clean, unprivileged Ubuntu container with --network none.
set -euo pipefail
. /etc/os-release
echo "$PRETTY_NAME, uid=$(id -u)"
test "$(id -u)" != 0
for bin in python3 git unzip sudo; do
    if command -v "$bin"; then exit 1; fi
done
export HOME='/tmp/CodeCards Test'
mkdir -p "$HOME"
cli=$HOME/.local/bin/codecards
sh /src/offline/install.sh --no-setup --require-all
"$cli" doctor
"$cli" setup --defaults
"$cli" start --port 0 --no-browser >/tmp/studio.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for i in {1..100}; do
    if [ -s "$HOME/.codecards-layer1/.studio.json" ]; then break; fi
    sleep .1
done
(
    cd "$HOME"/.local/share/codecards/releases/6.2.0-*
    rt=$PWD/.runtime
    . "$rt/env.sh"
    python3 -EsSB -X utf8 offline_worker.py --check
    test -x .runtime/roslyn/CodeCards.Roslyn
    python3 -EsB -c 'import polyglot; assert polyglot.ready()'
    python3 -EsB -X utf8 -m unittest -v test_polyglot test_sql51 test_v6 test_sql61 test_sql_audit61 test_sql62
    python3 -EsB -X utf8 -m unittest -v test_team test_studio5 test_source_bytes test_hub_worker
    python3 -EsB -X utf8 - <<'PY'
import sys,sqlite3,ssl,hashlib,json,ctypes,zlib,urllib.request,time,os,subprocess
from pathlib import Path
from jobs import Manager
assert Path(sys.executable).resolve().is_relative_to(Path('.runtime').resolve())
ssl_ctx = ssl.create_default_context()
assert ssl_ctx.get_ca_certs()
sqlite3.connect(':memory:').execute('create virtual table cards using fts5(text)')
subprocess.run(['ssh','-V'],check=True)
state = json.loads((Path.home()/'.codecards-layer1/.studio.json').read_text())
with urllib.request.urlopen(state['url'],timeout=5) as response:
    assert response.status == 200
    print('Loopback HTTP OK, SQLite FTS5 OK, TLS CA count',len(ssl_ctx.get_ca_certs()))
m=Manager(Path.home()/'sample')
j=m.start(dict(demo=True,auto=True,parsers=['builtin','ast','tree'],cards_only=True))
for i in range(600):
    if m.active is None:break
    time.sleep(.1)
row=m.items[j]
assert row['state']=='done',row.get('note')
assert row['counts']['cards']==10 and row['counts']['edges']==8,row['counts']
print('Offline demo PASS',row['counts'])
PY
)
kill "$pid"
wait "$pid"
trap - EXIT
sh /src/offline/install.sh --no-setup --require-all
"$cli" --version
sh /src/unpacked/install.sh --no-setup --require-all
"$cli" doctor
echo "$PRETTY_NAME portable PASS"
