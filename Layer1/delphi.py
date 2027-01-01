"""Delphi 7 subset: textual VCL events, same-class methods, literal DB wrappers.

Line ranges are 1-based, inclusive. Edges are source-level candidates only.
No symbol binding, preprocessing, database access or execution is performed.
"""
import re
from collections import defaultdict, namedtuple

_Token = namedtuple("_Token", "text key line last")
_IDENT = re.compile(r"[^\W\d]\w*")
_DBNAME = re.compile(r"[A-Za-z][\w$#]*(?:\.[A-Za-z][\w$#]*){0,2}", re.ASCII)
_METHOD = {"procedure", "function", "constructor", "destructor"}
_DIRECTIVE = set("""overload virtual override stdcall cdecl register pascal safecall reintroduce dynamic abstract
 message forward external inline assembler far near export platform deprecated library varargs static final""".split())
# Routines of the runtime library that read or change a text. None of them sends it anywhere.
_STRINGS = set("""pos posex ansipos length copy delete insert setlength stringreplace trim trimleft trimright uppercase lowercase
 ansiuppercase ansilowercase quotedstr concat leftstr rightstr midstr comparestr comparetext sametext ansicomparetext ansisametext
 containstext ansicontainstext startstext endstext reversestring dupestring adjustlinebreaks wraptext""".split())
_TOKENS = re.compile(
    r"\s+|//[^\n]*|\{[^}]*(?:\}|\Z)|\(\*.*?(?:\*\)|\Z)|"
    r"'(?:''|[^'\n])*(?:'|(?=\n)|\Z)|\w+|:=|.", re.S)
# A comment such as { $IFDEF X} is no directive. People switch one off that way.
_SETTING = re.compile(r"(?:\{|\(\*)\$(ifdef|ifndef|ifopt|if|elseif|else|endif|ifend)\b\s*(.*?)(?:\}|\*\)|\Z)", re.S)
_OBJECT = re.compile(r"\s*(object|inherited|inline)\s+(\w+)\s*:\s*(\w+)", re.I)
_EVENT = re.compile(r"\s*(On\w+)\s*=\s*(\w+)\s*$", re.I)


def _lex(text, gap, marks=None):
    """MARKS receives the build settings around the tokens: (number of tokens in front, IFDEF or ELSE or ENDIF, condition)."""
    tokens = []
    words = {}      # one copy of every name. Large projects hold millions of tokens
    line = 1
    for match in _TOKENS.finditer(text):
        x = match.group()
        if x[0].isalnum() or x[0] == "_":
            x, key = words.get(x) or words.setdefault(x, (x, x.casefold()))
            tokens.append(_Token(x, key, line, line))
            continue
        first = line
        line += x.count("\n")
        if x.isspace() or x.startswith("//"):
            continue
        if x.startswith(("{", "(*")):
            if not x.endswith("}" if x[0] == "{" else "*)"):
                gap("", first, line, "未結束的註解，後續內容略過")
            if re.match(r"(?:\{|\(\*)\s*\$\s*(?:if\w*|i|include)\b", x, re.I):
                gap("", first, line, "未展開條件編譯或 include，需核對建置設定")
            if marks is not None and (found := _SETTING.match(x.lower())):
                marks.append((len(tokens), found[1], " ".join(found[2].split())))
            continue
        if x.startswith("'") and x.count("'") % 2:
            gap("", line, line, "字串未結束，該行後段略過")
            continue
        x, key = words.get(x) or words.setdefault(x, (x, x.casefold()))
        tokens.append(_Token(x, key, first, line))
    return tokens


def _form(text, add, link, gap):
    root, stack = "", []
    for no, row in enumerate(text.splitlines(), 1):
        match = _OBJECT.match(row)
        if match:
            kind, name, cls = match.groups()
            if not stack:
                root = cls
            stack.append(name)
            if kind.lower() != "object":
                gap("", no, no, "繼承或嵌入表單的事件僅讀取當前檔案，需補查父表單")
            continue
        # Delphi collections have their own 'item ... end' blocks.
        if row.strip().lower() == "item":
            stack.append(None)
        elif re.fullmatch(r"\s*end>?\s*", row, re.I) and stack:
            stack.pop()
        elif stack and None not in stack:
            event = _EVENT.match(row)
            if not event:
                continue
            prop, handler = event.groups()
            if handler.casefold() == "nil":
                continue
            src = ".".join([root] + ([stack[-1]] if len(stack) > 1 else []) + [prop])
            add(src, "event", no, no)
            link(src, root + "." + handler, "BINDS", no, no)
    if not root or stack:
        gap("", 1, max(1, len(text.splitlines())), "文字 DFM 結構不完整或格式未支援")


def _semicolon(keys, i):
    depth = 0
    while i < len(keys):
        depth += (keys[i] in ("(", "[")) - (keys[i] in (")", "]"))
        if keys[i] == ";" and depth <= 0:
            return i
        i += 1
    return i


def _block_end(keys, i):
    """Matching end of the begin, try, case or asm at i."""
    depth = 0
    for j in range(i, len(keys)):
        if keys[j-1] == "." and j:
            continue
        if keys[j] in ("begin", "try", "case", "asm"):
            depth += 1
        elif keys[j] == "end":
            depth -= 1
            if not depth:
                return j
        elif keys[j] in _METHOD and keys[j-1] not in ("(", ",", ":=", "=", "to"):
            return None  # another routine starts before this one closes
    return None


def _nested_end(keys, i):
    """Index after a nested routine. None when a top-level routine starts here."""
    if keys[i+2:i+3] == ["."]:
        return None
    j = _semicolon(keys, i+1) + 1
    while j < len(keys) and keys[j] in _DIRECTIVE:
        final = keys[j] in ("forward", "external")
        j = _semicolon(keys, j) + 1
        if final:
            return j
    begin = _own_body(keys, j)[0]
    end = begin and _block_end(keys, begin)
    return end and end + 1


def _own_body(keys, i):
    """Skip local declarations. Return (own begin or None, first nested header or None)."""
    nested = None
    while i < len(keys):
        key = keys[i]
        if key in ("begin", "asm"):
            return i, nested
        if key in ("forward", "external", "implementation", "initialization", "finalization"):
            break
        if key == "record":
            while i < len(keys) and keys[i] != "end":
                i += 1
        elif key in _METHOD and keys[i-1] not in (":", "=", "to", "of"):
            after = _nested_end(keys, i)
            if not after:
                break
            nested = i if nested is None else nested
            i = after
            continue
        i += 1
    return None, nested


def _methods(tokens, add, gap):
    """Index implementation bodies. A nested routine belongs to the method around it."""
    t = tokens
    keys = [tok.key for tok in t]
    n = len(t)
    if "implementation" in keys:
        i = keys.index("implementation") + 1
    elif "unit" in keys:
        gap("", 1, t[-1].line, "找不到 implementation 區段")
        return
    else:
        i = 0  # Also permit isolated method excerpts.
    while i + 3 < n:
        if (keys[i] not in _METHOD or keys[i+2] != "." or
                not _IDENT.fullmatch(t[i+1].text) or not _IDENT.fullmatch(t[i+3].text)):
            i += 1
            continue
        start, name = t[i].line, t[i+1].text + "." + t[i+3].text
        i = _semicolon(keys, i+4) + 1
        begin, nested = _own_body(keys, i)
        if begin is None:
            gap(name, start, t[min(i, n)-1].last, "無法定位方法主體，可能為外部宣告或條件編譯")
            continue
        end = _block_end(keys, begin)
        if end is None:
            gap(name, start, t[begin].last, "無法確認方法結尾，此段略過")
            i = begin + 1
            continue
        add(name, "method", start, t[end].last)
        yield name, t[begin if nested is None else nested:end+1]
        i = end + 1


def _calls(name, tokens, members, wrappers, link, gap):
    keys = [t.key for t in tokens]
    cls = name.split(".")[0].casefold()
    if "asm" in keys:
        gap(name, tokens[0].line, tokens[-1].last, "含組合語言，未分析呼叫")
        return
    ambiguous = "with" in keys
    if ambiguous or "inherited" in keys:
        gap(name, tokens[0].line, tokens[-1].last, "with 或 inherited 的目標需另行確認")
    for i, tok in enumerate(tokens):
        if not _IDENT.fullmatch(tok.text) or keys[i-1] in {".", "@", "inherited"}:
            continue
        j = i + 1
        while j + 1 < len(tokens) and keys[j] == "." and _IDENT.fullmatch(tokens[j+1].text):
            j += 2
        target = "".join(keys[i:j])
        local = target.removeprefix("self.")
        after = keys[j] if j < len(keys) else ""
        if after == "(" and (target in wrappers or local in wrappers):
            # A concatenated or computed first argument cannot prove a target.
            arg = tokens[j+1] if j+1 < len(tokens) else tokens[j]
            if (j+2 < len(tokens) and keys[j+2] in {",", ")"} and
                    arg.text.startswith("'") and _DBNAME.fullmatch(arg.text[1:-1])):
                link(name, arg.text[1:-1], "DB_CALL", tok.line, tokens[j+2].last)
            else:
                gap(name, tok.line, arg.last, "DB 呼叫目標為動態名稱或非單一字串，需查連線與執行紀錄")
        elif (cls, local) in members and (not ambiguous or target.startswith("self.")):
            statement = (keys[i-1] in {"begin", ";", "then", "else", "do", "try", "finally", "except", ":", "repeat"}
                         and after in {";", "end", "else", "until"})
            if after != "(" and not statement:
                continue
            options = members[cls, local]
            if len(options) == 1:
                link(name, options[0], "CALLS", tok.line, tokens[j-1].last)
            else:
                gap(name, tok.line, tokens[j-1].last, "同名或多載方法無法唯一解析，請核對參數及建置範圍")


def extract(files: dict[str, str], wrappers: list[str]) -> dict:
    out = {"symbols": [], "edges": [], "gaps": []}
    members, bodies = defaultdict(list), []
    wrappers = {s.strip().casefold() for s in wrappers if s.strip()}

    def add(name, kind, start, end):
        out["symbols"].append(dict(name=name, kind=kind, path=path, start=start, end=end))

    def link(src, dst, kind, start, end):
        out["edges"].append(dict(src=src, dst=dst, kind=kind, path=path, start=start, end=end))

    def gap(src, start, end, reason):
        out["gaps"].append(dict(src=src, path=path, start=start, end=end, reason=reason))

    for path, text in sorted(files.items()):
        text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        if path.lower().endswith(".dfm"):
            if text.startswith("TPF0") or "\0" in text:
                gap("", 1, 1, "二進位 DFM 需先轉成文字副本")
            else:
                _form(text, add, link, gap)
        elif path.lower().endswith(".pas"):
            for name, body in _methods(_lex(text, gap), add, gap):
                members[tuple(name.casefold().split("."))].append(name)
                bodies.append((path, name, body))
    for path, name, body in bodies:
        if len(members[tuple(name.casefold().split("."))]) > 1:
            gap(name, body[0].line, body[-1].line, "同名或多載方法的呼叫路徑略過")
            continue
        _calls(name, body, members, wrappers, link, gap)
    return out
