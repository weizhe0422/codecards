#!/bin/bash
set -euo pipefail
testhome=$(mktemp -d)
export HOME="$testhome/Test Home"
mkdir "$HOME"
cli="$HOME/.local/bin/codecards"
sh "$1/install.sh" --no-setup
"$cli" --version
"$cli" setup --defaults
sha256sum "$HOME/.codecards-layer1/workspace.json" > "$testhome/before"
sh offline/install.sh --no-setup --require-all
"$cli" doctor
sh offline/install.sh --undo
"$cli" --version | grep '4.0.0'
sh offline/install.sh --no-setup --require-all
sha256sum -c "$testhome/before"
(
    cd "$HOME"/.local/share/codecards/releases/4.0.1-*
    rt=$PWD/.runtime
    . "$rt/env.sh"
    python3 -EsB -X utf8 -m unittest -q
    node test_atlas.js
)
mkdir "$testhome/bad"
cp offline/* "$testhome/bad"
printf x >> "$testhome/bad/CodeCards-4.0.1-Ubuntu.zip.001"
if sh "$testhome/bad/install.sh" --no-setup; then exit 1; fi
"$cli" --version | grep '4.0.1'
echo 'Upgrade, rollback, checksum PASS'
