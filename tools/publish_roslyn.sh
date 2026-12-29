#!/bin/bash
# Cross-publish self-contained runtimes. Preserve all native assemblies and notices.
set -euo pipefail
sdk=$(dirname "$(readlink -f "$(command -v dotnet)")")
for rid in linux-x64 osx-arm64 osx-x64; do
    folder="$PWD/vendor/$rid"
    dotnet publish tools/roslyn -c Release -r "$rid" --self-contained true -o "$folder"
    for file in LICENSE.txt ThirdPartyNotices.txt; do
        origin=$(find "$sdk" -maxdepth 1 -iname "$file" | head -1)
        test -s "$origin"
        cp "$origin" "$folder/$file"
    done
    cp "$HOME/.nuget/packages/microsoft.codeanalysis.common/4.14.0/ThirdPartyNotices.rtf" "$folder/" 2>/dev/null || true
    file "$folder/CodeCards.Roslyn"
done
printf 'class A { void Test() { Db.Call("PKG.RUN"); }}' | vendor/linux-x64/CodeCards.Roslyn | grep PKG.RUN
