#!/bin/bash
# Use prebuilt targets in release CI, or build locally with the .NET 10 SDK.
set -euo pipefail
if [ "${1:-}" != --prebuilt ]; then bash tools/publish_roslyn.sh; fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
tar xzf vendor/runtime.tar.gz -C "$tmp"
rm -rf "$tmp/roslyn"
cp -R vendor/linux-x64 "$tmp/roslyn"
printf 'class A { void Test() { Db.Call("PKG.RUN"); }}' | "$tmp/roslyn/CodeCards.Roslyn" | grep PKG.RUN
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$tmp" -cf - . | gzip -n >vendor/runtime.tar.gz
