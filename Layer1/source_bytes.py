"""From the bytes of a source file to its text. One bad character never costs the whole file.

A file is read as UTF-8, then in the configured code page, as always. Only a file that neither can
read comes further. There a user-defined Big5 character keeps the private code point that Windows
gives it, a byte that belongs to no character becomes U+FFFD, and the file reports how many it has.
No other encoding is guessed. Its text stays unreadable and the program around it is kept.
"""
import codecs
import re

BAD = '\ufffd'
_MARK = re.compile('[\ufffd\ue000-\uf848]')
# Python ends a line at these as well. Git, editors and the parsers do not, and every line number behind one would be wrong.
_NO_BREAK = re.compile('[\v\f\x85\u2028\u2029]')
# NUL and every other control that is no blank. Next to a word such a character may stand for a lost one, so the word is
# no name any more. Elsewhere it is a blank, as compilers read it. \x1c-\x1e also end a line for Python alone.
_STRAY = re.compile(r'[\x00-\x08\x0e-\x1f\x7f-\x84\x86-\x9f]+')
_END = '\x1a'           # DOS ends a text file with it. Some tools fill up the rest of the block
_FEEDS = bytes.maketrans(b'\v\f', b'\n\n')
_CONTROL = bytes(set(range(32)) - set(b'\b\t\n\v\f\r\x1a\x1b'))
_BREAK = re.compile(rb'(\r\n|\r|\n)')
_HIGH = re.compile(rb'[\x80-\xff]')
_TWO = re.compile(rb'[\xc2-\xdf][\x80-\xbf]')
_MORE = re.compile(rb'\xe0[\xa0-\xbf][\x80-\xbf]|[\xe1-\xec\xee\xef][\x80-\xbf]{2}|\xed[\x80-\x9f][\x80-\xbf]|'
                   rb'\xf0[\x90-\xbf][\x80-\xbf]{2}|[\xf1-\xf3][\x80-\xbf]{3}|\xf4[\x80-\x8f][\x80-\xbf]{2}')
_UNITS = re.compile(rb'[\x00-\x7f]+|[\x81-\xfe][\x40-\x7e\xa1-\xfe]|[\x80-\xff]')


def _binary(raw):
    """Source code holds a stray control character at most. Compiled and encrypted files are full of them."""
    stray = len(raw)-len(raw.translate(None, _CONTROL))
    return raw.startswith((b'TPF0', b'\xff\n\0')) or stray > min(3+len(raw)//100, len(raw)//2)


def _utf8(line):
    """Three bytes or more that fit together do not happen by accident where the rest of the line fits as well."""
    if _MORE.search(line):
        try:
            return line.decode('utf-8')
        except UnicodeDecodeError:
            return None


def _private(pair):
    """Where Windows puts a user-defined character of Big5. U+FFFD for a pair that is no character at all."""
    lead, at = pair[0], pair[1]-(0x40 if pair[1] < 0x7f else 0x62)
    if lead >= 0xfa:
        return chr(0xe000+(lead-0xfa)*157+at)
    if lead <= 0x8d:
        return chr(0xeeb8+(lead-0x81)*157+at)
    if lead <= 0xa0:
        return chr(0xe311+(lead-0x8e)*157+at)
    return chr(0xf672+(lead-0xc6)*157+at) if b'\xc6\xa1' <= pair <= b'\xc8\xfe' else BAD


def _big5(line):
    """Two bytes that belong together stay together, known or not, so that the next character keeps its meaning."""
    out = []
    for unit in _UNITS.findall(line):
        try:
            out.append(unit.decode('cp950'))
        except UnicodeDecodeError:
            out.append(_private(unit) if len(unit) == 2 else BAD)
    return ''.join(out)


def _weigh(lines):
    """Count what speaks for Big5 and what against it. Its frequent characters come first in the code page.
    Other encodings that are read as Big5 land behind them, or break."""
    often = other = words = early = 0
    for unit in (u for line in lines for u in _UNITS.findall(line) if u[0] > 127):
        pair = len(unit) == 2
        if pair and (b'\xa1' <= unit < b'\xc6\xa1' or b'\xf9\xd6' <= unit < b'\xfa'):
            often += 1
            words += b'\xa4' <= unit < b'\xc6\xa1'
            early += b'\xa4' <= unit < b'\xb0'      # up to nine strokes, half of any Chinese text
        elif not (pair and (b'\xc6\xa1' <= unit <= b'\xc8\xfe' or unit >= b'\xfa')):
            other += 1                              # user-defined characters count for neither side
    return (0, often+other) if words >= 8 and early*20 < words else (often, other)


def _looks_utf8(raw):
    """Two bytes can fit together by accident, three hardly ever."""
    left, more = _MORE.subn(b' ', raw)
    left, two = _TWO.subn(b' ', left)
    return 3*more+two > 2*len(_HIGH.findall(left))


def _repair(lines, encoding, marked):
    """The text of each line of a file that no single encoding can read, and whether its encoding is known."""
    utf8 = marked or _looks_utf8(b'\n'.join(lines))
    big5 = codecs.lookup(encoding).name in ('cp950', 'big5')
    often, other = (1, 0) if utf8 or not big5 else _weigh(x for x in lines if not x.isascii() and _utf8(x) is None)
    known = 0 < often and 2*other <= often+1
    def decode(line):
        text = line.decode('ascii') if line.isascii() else _utf8(line)
        if text is not None:
            return text
        if not known:
            return line.decode('ascii', 'replace')
        if utf8:
            try:
                return line.decode('utf-8')
            except UnicodeDecodeError:
                # Big5 pasted into a file that is UTF-8. One pair alone proves nothing.
                often, other = (0, 1) if not big5 or _looks_utf8(line) else _weigh([line])
                return _big5(line) if often > 1 and not other else line.decode('utf-8', 'replace')
        return _big5(line) if big5 else line.decode(encoding, 'replace')
    return [decode(line) for line in lines], known


def _clear(line):
    """The line without stray controls, and how many of them the report has to name."""
    count = 0
    def swap(found):
        nonlocal count
        a, b = found.span()
        beside = line[max(a-1, 0):a]+line[b:b+1]
        damaged = any(c.isalnum() or c in '_$#"' or _MARK.match(c) for c in beside)
        count += b-a if damaged else found[0].count('\0')
        return (BAD if damaged else ' ')*(b-a)
    return _STRAY.sub(swap, line), count


def read(raw, encoding):
    """Return the text, and None or (first line, what was not readable). ValueError when it is no text at all."""
    codecs.lookup(encoding)
    wide = raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    if raw.startswith(b'TPF0') or not wide and b'\0' in raw and _binary(raw):
        raise ValueError('binary source or UTF-16 without BOM')
    feeds = 0 if wide else raw.count(b'\v')+raw.count(b'\f')
    if feeds and feeds > len(_BREAK.findall(raw)):
        raw = raw.translate(_FEEDS)         # some tool made them the line ends of this file
    body = raw
    marked = raw.startswith(codecs.BOM_UTF8)
    text, known, lost = None, True, {}
    for name in ('utf-16',) if wide else ('utf-8-sig',) if marked else ('utf-8', encoding):
        try:
            text = body.decode(name)
            break
        except UnicodeDecodeError:
            pass
    if text is None:
        if wide:
            parts = re.split('(\r\n|\r|\n)', body.decode('utf-16', 'replace'))
        elif _binary(raw):
            raise ValueError('binary source')
        else:
            parts = _BREAK.split(body[3*marked:])
            lines, known = _repair(parts[::2], encoding, marked)
            parts = [x.decode('ascii') if n % 2 else lines[n//2] for n, x in enumerate(parts)]
        text = ''.join(parts)
        lost = {n: len(_MARK.findall(x)) for n, x in enumerate(parts[::2], 1)}
    text = _NO_BREAK.sub(' ', text)
    end = text.find(_END, len(text.rstrip('\0\r\n\t '+_END)))
    if end >= 0:
        text = text[:end]+text[end:].replace(_END, ' ').replace('\0', ' ')
    if _STRAY.search(text):
        parts = re.split('(\r\n|\r|\n)', text)
        for i in range(0, len(parts), 2):
            parts[i], count = _clear(parts[i])
            if count:
                lost[i//2+1] = lost.get(i//2+1, 0)+count
        text = ''.join(parts)
    rows = [n for n, count in lost.items() if count]
    if not rows:
        return text, None
    total = sum(lost.values())
    where = '第 '+'、'.join(map(str, rows[:3]))+(f' 行等 {len(rows)} 行' if len(rows) > 3 else ' 行')
    return text, (rows[0], f'{where}有 {total} 個造字或無法辨識的字元，其餘內容照常建卡。' if known else
                  f'檔案不是 UTF-8 或 Big5，{total} 個非英文字元以 {BAD} 代替，其餘內容照常建卡。')
