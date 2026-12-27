#!/usr/bin/env python3
"""Build and query a commit-pinned, offline Delphi/PL/SQL source index.

Python 3.8+, Git, and Python's sqlite3 with FTS5. No pip install.
Build one new database per snapshot. Search takes a literal or token phrase.
"""
import argparse
import codecs
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

DELPHI = {".pas", ".dpr", ".dpk", ".inc"}
SQL = {".sql", ".ddl", ".plsql", ".pls", ".plb", ".pck", ".pkb", ".pks", ".prc", ".fnc", ".trg", ".spc", ".bdy"}
SUPPORTED = DELPHI | SQL | {".dfm"}
WINDOW, OVERLAP = 80, 12
HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
PASCAL_ANCHOR = re.compile(
    r"^\s*(?:class\s+)?(?:procedure|function|constructor|destructor)\s+([\w.]+)", re.I)
SQL_ANCHOR = re.compile(
    r'^\s*(?:create\s+(?:or\s+replace\s+)?(?:(?:non)?editionable\s+)?)?'
    r'(?:package(?:\s+body)?|procedure|function|trigger)\s+([\w."$#]+)', re.I)
DFM_ANCHOR = re.compile(r"^\s*(?:object|inherited|inline)\s+([\w.]+)", re.I)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          stdout=subprocess.PIPE).stdout


def source_text(raw, encoding):
    if raw.startswith(b"TPF0"):
        raise ValueError("binary DFM")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16")
    if b"\0" in raw:
        raise ValueError("binary source or UTF-16 without BOM")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode(encoding)


def chunks(lines, extension):
    # An anchor is a navigation hint, not a parsed scope or a call edge.
    pattern = (PASCAL_ANCHOR if extension in DELPHI else
               DFM_ANCHOR if extension == ".dfm" else SQL_ANCHOR)
    starts = [(0, "")]
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            if index == starts[-1][0]:
                starts.pop()
            starts.append((index, match.group(1)))
    for (start, anchor), (end, _) in zip(starts, starts[1:] + [(len(lines), "")]):
        while start < end:
            stop = min(start + WINDOW, end)
            body = "\n".join(lines[start:stop])
            if body.strip():
                yield anchor, start + 1, stop, body
            if stop == end:
                break
            start = stop - OVERLAP


def searchable(text):
    # Split Han characters so a literal substring also works inside a Chinese sentence.
    return HAN.sub(r" \g<0> ", text)


def build(args):
    codecs.lookup(args.encoding)
    if args.ref.startswith("-"):
        raise ValueError("ref must be a commit, branch, or tag")
    commit = git(args.repo, "rev-parse", "--verify", args.ref + "^{commit}").decode().strip()
    entries = git(args.repo, "ls-tree", "-rz", "--full-tree", commit).split(b"\0")
    path = Path(args.db)
    # Create exclusively so a typo or a second builder cannot overwrite an existing file.
    with path.open("xb"):
        pass
    con = None
    skipped = files = count = 0
    complete = False
    try:
        con = sqlite3.connect(path)
        con.execute("BEGIN")
        con.execute("CREATE TABLE snapshot(commit_id TEXT)")
        con.execute("INSERT INTO snapshot VALUES (?)", (commit,))
        con.execute("CREATE TABLE chunks(id INTEGER PRIMARY KEY, path TEXT, anchor TEXT, "
                    "first_line INTEGER, last_line INTEGER, body TEXT)")
        con.execute("CREATE VIRTUAL TABLE terms USING fts5(anchor, code)")
        for entry in filter(None, entries):
            header, raw_path = entry.split(b"\t", 1)
            mode, kind, oid = header.split()
            name = raw_path.decode("utf-8", errors="backslashreplace")
            ext = Path(name).suffix.lower()
            if ext not in SUPPORTED or kind != b"blob" or mode not in (b"100644", b"100755"):
                continue
            raw = git(args.repo, "cat-file", "blob", oid.decode())
            try:
                content = source_text(raw, args.encoding)
            except ValueError as exc:
                skipped += 1
                print(f"SKIP {name}: {exc}", file=sys.stderr)
                continue
            files += 1
            for anchor, start, end, body in chunks(content.splitlines(), ext):
                row = con.execute("INSERT INTO chunks(path,anchor,first_line,last_line,body) "
                                  "VALUES (?,?,?,?,?)", (name, anchor, start, end, body))
                con.execute("INSERT INTO terms(rowid,anchor,code) VALUES (?,?,?)",
                            (row.lastrowid, searchable(anchor), searchable(body)))
                count += 1
        if not count:
            raise ValueError("No source chunks indexed. Check the Git ref, file types and encoding.")
        con.commit()
        complete = True
    finally:
        if con is not None:
            con.close()
        if not complete:
            path.unlink()
    print(f"commit={commit} files={files} chunks={count} skipped={skipped} db={path}")


def search(args):
    needle = args.query.strip()
    if not needle or not any(ch.isalnum() for ch in needle):
        raise ValueError("Enter a symbol, error code, or message containing letters or digits")
    if args.limit < 1:
        raise ValueError("--limit must be positive")
    uri = Path(args.db).resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        commit = con.execute("SELECT commit_id FROM snapshot").fetchone()[0]
        phrase = '"' + searchable(needle).replace('"', '""') + '"'
        rows = con.execute(
            "SELECT c.path,c.anchor,c.first_line,c.last_line,c.body "
            "FROM terms JOIN chunks c ON c.id=terms.rowid WHERE terms MATCH ? "
            "ORDER BY (instr(lower(c.body),lower(?))>0) DESC, bm25(terms,2.0,1.0),c.id LIMIT ?",
            (phrase, needle, args.limit)).fetchall()
    finally:
        con.close()
    print(f"commit={commit}")
    for file, anchor, start, end, body in rows:
        print(f"\n{file}:{start}-{end}  anchor={anchor or '(file)'}")
        lines = body.splitlines()
        hits = [i for i, line in enumerate(lines) if needle.casefold() in line.casefold()]
        for i in (hits[:3] if hits else range(min(3, len(lines)))):
            print(f"  {start+i:>5} | {lines[i][:300]}")
    if not rows:
        print("No matching chunks.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    builder = commands.add_parser("build", help="Build a new database from one Git revision")
    builder.add_argument("--repo", required=True, help="Path to a local Git repository")
    builder.add_argument("--ref", default="HEAD", help="Branch, tag or commit; default HEAD")
    builder.add_argument("--db", required=True, help="New local SQLite output file")
    builder.add_argument("--encoding", default="cp950", help="Fallback after UTF-8; default cp950")
    finder = commands.add_parser("search", help="Find a phrase in code or declaration anchors")
    finder.add_argument("--db", required=True)
    finder.add_argument("query")
    finder.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    try:
        (build if args.command == "build" else search)(args)
    except (OSError, ValueError, LookupError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
