# Native adapters

The release includes ready-to-run x86-64 Linux binaries. No rebuild is required for these targets. The command-line programs accept no paths or parameters. They read a normalized UTF-8 file named input.pas in an isolated working directory. Python consumes their outputs without running any input source. Run only on trusted code under a non-privileged account.

The source folder contains upstream archives and licenses. Extract them in a fresh copy of this directory. Keep the notices in the original source files.

- Isopod/tree-sitter-pascal at 576a5c2d1817ae4737e7159e72052eba9f0c6d82 (MIT).
- tree-sitter/tree-sitter v0.25.2 (MIT). tscli.c links the runtime directly.
- RomanYankovsky/DelphiAST at 38402535ad6018b981f08920836aac99b554cb86. The archive includes the actual modified Source, project license and README. The SimpleParser.pas compatibility changes are documented in patch.py. The string helper is renamed and receives UTF-8 without BOM from the host. The original file notices still apply. FPC 3.2.2 supplies Generics.Collections and SysUtils.TStringBuilder. StringBuilderUnit.pas is the corresponding compatibility unit.
- Ubuntu package uses GCC on Debian 13 and FPC 3.2.2 with Linux RTL, FCL and rtl-generics units.

Rebuild examples on a locally provisioned Linux x86-64 workstation with gcc and fpc. For Windows, use a Windows build of FPC with Win64 units and a native C toolchain or a corresponding cross-compiler.

```sh
T=tree-sitter-0.25.2/lib
G=tree-sitter-pascal-master/src
gcc -O2 -s -I"$T/include" -I"$T/src" -I"$G" tscli.c "$T/src/lib.c" "$G/parser.c" -o tscli
S=DelphiAST-master/Source
mkdir -p build
fpc -Mdelphi -O2 -Ct -B -Xs -Fu"$S" -Fu"$S/SimpleParser" -Fi"$S/SimpleParser" -Fu"$S/FreePascalSupport" -FUbuild -FE. astcli.pas
```
