"""Do the captions of a project lead to their methods, and does any lead to a wrong one?

python3 -B tools/check_captions.py PROJECT [CHECKOUT]

PROJECT is a Git repository with text form files (.dfm). CHECKOUT is the CodeCards version to measure, this one by default,
so that two versions can be compared. The forms are read a second time here, by tokens and a grammar. This reader shares
nothing with CodeCards and knows no rows or indentation, so a mistake of one does not hide in the other. Then every
caption is put to the search of the team workspace. Everything happens in a temporary folder, and nothing is sent anywhere.

links               links from a caption to a method. Each is checked by form, row of the event, caption and method.
wrong               the links that differ from what the second reader says
captions            components with a caption and an event, counted one by one
linked              of them, those with a link to the method of their own event
no_single_method    of them, those whose events have no method or more than one
own_method          the search for the caption finds the method of this very component, known by form, component and event.
                    top20 wants all its methods among the twenty results, top1 wants one of them first.
same_caption        the search finds a method behind any component that says the same. Where many buttons say the same,
                    this is the most that a search for the caption alone can promise.
with_documents      the same counts when twenty documents whose titles hold the caption lead to other cards
"""
import json
import re
import sys
import tempfile
import time
import zlib
from collections import defaultdict, namedtuple
from pathlib import Path

HAN = '[\u3400-\u9fff]'
Pair = namedtuple('Pair', 'path component caption event row method')
_TOKEN = re.compile(r"(?P<line>\n)|(?P<blank>[ \t\r\f\v\ufeff]+)|(?P<text>(?:'(?:[^'\n]|'')*'|\#\$[0-9A-Fa-f]+|\#\d+)+)|(?P<data>\{[^}]*\})"
                    r"|(?P<name>[^\W\d][\w.]*)|(?P<number>-?\$?[0-9A-Fa-f][\w.+-]*)|(?P<sign>.)")


class Reader:
    """One text form. OWN is a list of (component, caption, [(event, row, handler)]), each for one component alone."""
    def __init__(self, source):
        self.tokens, row = [], 1
        for m in _TOKEN.finditer(source):
            if m.lastgroup not in ('line', 'blank'):
                self.tokens.append((m.lastgroup, m[0], row))
            row += m[0].count('\n')
        self.at, self.own = 0, []
        self.form = self.component()
        if self.at < len(self.tokens):
            raise ValueError('There is more behind the form')

    def word(self, ahead=0):
        return self.tokens[self.at+ahead][1].lower() if self.at+ahead < len(self.tokens) else ''

    def skip(self, last):
        while self.word() != last:
            self.at += 1
            if self.at >= len(self.tokens):
                raise ValueError(f'No {last}')
        self.at += 1

    @staticmethod
    def units(text):
        """Delphi keeps UTF-16. Both halves of a rare character can have a code of their own."""
        return b''.join(int(m[3], 16 if m[2] else 10).to_bytes(2, 'little') if m[3] else m[1].replace("''", "'").encode('utf-16-le')
                        for m in re.finditer(r"'((?:[^'\n]|'')*)'|#(\$?)([0-9A-Fa-f]+)", text))

    def value(self):
        """A text, a name, or None for anything else."""
        kind, text, _ = self.tokens[self.at]
        self.at += 1
        if kind == 'text':
            parts = [self.units(text)]
            while self.word() == '+' and self.tokens[self.at+1][0] == 'text':
                parts.append(self.units(self.tokens[self.at+1][1]))
                self.at += 2
            return 'text', b''.join(parts).decode('utf-16-le', 'replace')
        if text == '(':
            while self.word() != ')':
                self.value()
            self.at += 1
        elif text == '[':
            self.skip(']')
        elif text == '<':
            while self.word() != '>':
                self.at += 1        # item
                if self.word() == '[':
                    self.skip(']')
                while self.word() != 'end':
                    self.property()
                self.at += 1
            self.at += 1
        return kind, text

    def property(self):
        kind, name, row = self.tokens[self.at]
        if kind != 'name' or self.word(1) != '=':
            raise ValueError(f'Row {row} is no property')
        self.at += 2
        return name.lower(), row, *self.value()

    def component(self):
        """object Name: TClass [1] .. end. Returns the class."""
        row = self.tokens[self.at][2]
        name, self.at = '', self.at+1
        if self.word(1) == ':':
            name, self.at = self.tokens[self.at][1], self.at+2
        cls, self.at = self.tokens[self.at][1], self.at+1
        if self.word() == '[':
            self.skip(']')
        caption, events = '', []
        while self.word() != 'end':
            if self.word() in ('object', 'inherited', 'inline') and self.word(1) != '=':
                self.component()
                continue
            prop, place, kind, text = self.property()
            if prop == 'caption' and kind == 'text':
                caption = text
            elif prop.startswith('on') and kind == 'name' and text.lower() not in ('nil', 'true', 'false'):
                events.append((prop, place, text))
        self.at += 1
        if caption:
            self.own.append(((row, name or cls), caption, events))
        return cls


def readable(caption):
    """The rule for captions that designers stretch: blanks between two Chinese characters and line ends do not count."""
    text = re.sub(rf'(?<={HAN})\s+(?={HAN})', '', caption.replace('\r\n', '\n').replace('\r', '\n'))
    return re.sub(r'\s*\n\s*', ' ', text)


def pairs(path, source):
    form = Reader(source)
    return [Pair(path, part, readable(caption), event, row, f'{form.form}.{handler}'.casefold())
            for part, caption, events in form.own for event, row, handler in events]


def measure(project, checkout):
    sys.path.insert(0, str(Path(checkout).resolve()/'Layer1'))
    import app
    import jobs
    import retrieve
    import team
    with tempfile.TemporaryDirectory() as tmp, app.start_server(Path(tmp)/'runs', private=True) as server:
        hub, project = server.hub, Path(project).resolve()
        ask = lambda action, **values: hub.dispatch(dict(action=action, **values), True)
        branch = jobs.git(project, 'symbolic-ref', '--short', 'HEAD').strip()
        sid = ask('register', name='Check', site='Check', branch=branch, repo=str(project))['sid']
        while hub.running:
            time.sleep(.1)
        job = ask('state', sid=sid)['queue'][0]
        if job['status'] != 'done':
            raise SystemExit('The index failed: '+str(job['detail']))
        with hub.db() as db:
            doc = json.loads(zlib.decompress(db.execute('select compressed from originals').fetchone()[0]))
            edges = json.loads(db.execute('select edges from snapshots').fetchone()[0])
            cards = [json.loads(body) for body, in db.execute('select body from cards where snap=(select max(id) from snapshots)')]
            files = {path: zlib.decompress(body).decode() for path, body in db.execute(
                "select p.path,b.body from source_path p join source_blob b on b.id=p.blob where lower(p.path) like '%.dfm'")}
        truth, unread = [], []
        for path, source in sorted(files.items()):
            try:
                truth += pairs(path, source)
            except (ValueError, IndexError):
                unread.append(path)         # binary, or damaged
        place = {e['id']: (e['path'], e['start_line']) for e in doc['evidence']}
        name, key = {c['id']: c['name'].casefold() for c in doc['cards']}, {c['id']: c['match_key'][:24] for c in doc['cards']}
        bound, parts, behind = defaultdict(set), defaultdict(list), defaultdict(set)
        for b in doc['binding']:
            bound[place[b['evidence_id']]].add(key[b['target']])
        for p in truth:
            parts[p.path, p.component].append(p)
            behind[p.caption.strip()] |= bound[p.path, p.row]
        links = {(*place[x['evidence_id']], x['caption'], name[x['target']]) for x in doc['ui_label']}
        right = {(p.path, p.row, p.caption, p.method) for p in truth}
        wrong = sorted(x for x in links-right if x[0] not in unread)
        real, built, found = retrieve.index, retrieve.index(doc), defaultdict(dict)
        retrieve.index = lambda other: built if other is doc else real(other)       # the same for every question
        try:
            for q in sorted(behind):
                others = [c['id'] for c in cards if c['id'] not in behind[q]][:20]
                for way, docs in (('alone', []), ('with_documents', [dict(uid=uid, title=f'{q} manual {n}') for n, uid in enumerate(others)])):
                    found[way][q] = team.rank(cards, edges, docs, q, doc)
        finally:
            retrieve.index = real
    result = dict(commit=jobs.git(project, 'rev-parse', 'HEAD').strip(), forms=len(files), unread=unread, links=len(links), wrong=wrong)
    for group, test in (('all', ''), ('Chinese', HAN)):
        chosen = [ps for ps in parts.values() if re.search(test, ps[0].caption)]

        def counts(way):
            own = same = own_first = same_first = 0
            for ps in chosen:
                question, mine = ps[0].caption.strip(), set().union(*(bound[p.path, p.row] for p in ps))
                hits, alike = found[way][question], behind[question]
                own += bool(mine) and mine <= set(hits)
                own_first += bool(mine & set(hits[:1]))
                same += bool(alike & set(hits))
                same_first += bool(alike & set(hits[:1]))
            return dict(own_method=dict(top1=own_first, top20=own), same_caption=dict(top1=same_first, top20=same))
        result[group] = dict(
            captions=len(chosen),
            linked=sum(any((p.path, p.row, p.caption, p.method) in links for p in ps) for ps in chosen),
            no_single_method=sum(not any(bound[p.path, p.row] for p in ps) for ps in chosen),
            **counts('alone'), with_documents=counts('with_documents'))
    return result


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    outcome = measure(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else Path(__file__).resolve().parents[1])
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
    if outcome['wrong']:
        raise SystemExit('A caption leads to a wrong method.')
