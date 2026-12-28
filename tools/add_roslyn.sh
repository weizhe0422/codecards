#!/bin/bash
# Build-time only, on a connected Linux x64 release machine with .NET SDK 10.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
tar xzf vendor/runtime.tar.gz -C "$tmp"
rm -rf "$tmp/roslyn"
dotnet publish tools/roslyn -c Release -r linux-x64 --self-contained true -o "$tmp/roslyn"
root=$(dirname "$(readlink -f "$(command -v dotnet)")")
for file in LICENSE.txt ThirdPartyNotices.txt; do
    origin=$(find "$root" -maxdepth 1 -iname "$file" | head -1)
    test -s "$origin"
    cp "$origin" "$tmp/roslyn/$file"
done
printf 'class A { void Test() { throw new Exception(); }}' | "$tmp/roslyn/CodeCards.Roslyn" | grep 'A.Test'
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$tmp" -cf - . | gzip -n >vendor/runtime.tar.gz
