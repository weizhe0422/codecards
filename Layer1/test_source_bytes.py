"""One bad character must not hide a file. What nobody can read is marked and reported, never guessed."""
import json, random, re, tempfile, unittest
from pathlib import Path
import build_cards, code_index, intelligence, parser_port, polyglot, source_audit, source_bytes

BIG5 = lambda text: text.encode('cp950')
EUDC = b'\xfa\x40'          # the first user-defined character of Big5
PAS = '''unit uLot;
interface
uses Forms, DBTables;
type TfrmLot = class(TForm)
  Q: TQuery;
  procedure A;
  procedure B;
end;
implementation
procedure TfrmLot.A;
begin
  %s
  Q.SQL.Text := '%s';
  Q.Open;
end;
procedure TfrmLot.B;
begin
  Q.SQL.Text := 'SELECT * FROM NEXT_T';
  Q.Open;
end;
end.
'''
SQL = '''CREATE OR REPLACE PROCEDURE P_A IS
BEGIN
  %s
  FOR r IN (%s) LOOP NULL; END LOOP;
END;
/
CREATE OR REPLACE PROCEDURE P_B IS
BEGIN
  DELETE FROM NEXT_T;
END;
/
'''
CS = '''using System.Data.SqlClient;
class Lot {
  void A(SqlConnection c) { %s
    var q = new SqlCommand("%s", c); q.ExecuteReader(); }
  void B(SqlConnection c) { var q = new SqlCommand("SELECT * FROM NEXT_T", c); q.ExecuteReader(); }
}
'''


def build(files, encoding='cp950'):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'src').mkdir()
        for name, raw in files.items():
            (root/'src'/name).write_bytes(raw)
        (root/'config.json').write_text(json.dumps(dict(
            system='T', fab='F', environment='DEV', revision='r', fallback_encoding=encoding, wrappers=['Db.Call'], patterns=[], reviewed=[], allow_empty=True,
            languages=['pas', 'sql']+['cs']*any(n.endswith('.cs') for n in files), parser='builtin', parser_version=parser_port.BUILD['builtin'], preprocess=False, defines=[])))
        return build_cards.compile_cards(root/'src', root/'config.json', root/'out', cards_only=True)


def tables(result):
    name = {c['id']: c['name'] for c in result['cards']}
    return sorted((name[e['src']].split('.')[-1], name[e['dst']]) for e in result['edge'] if e['kind'] in ('READS', 'DELETES'))


def routines(result):
    return sorted(c['name'].split('.')[-1] for c in result['cards'] if c['type'] == 'CODE')


class Text(unittest.TestCase):
    def read(self, raw, encoding='cp950'):
        text, lost = source_bytes.read(raw, encoding)
        return text, lost and lost[0], lost and lost[1]

    def test_clean_files_are_read_as_before(self):
        for raw, text in ((b'x := 1;\r\n', 'x := 1;\r\n'), ('訂單'.encode(), '訂單'), ('\ufeff訂單'.encode(), '訂單'), (BIG5('訂單'), '訂單'),
                          ('\ufeff訂單'.encode('utf-16-le'), '訂單'), ('\ufeff訂單'.encode('utf-16-be'), '訂單'), (b'', ''), ('\ue000\ufffd'.encode(), '\ue000\ufffd')):
            self.assertEqual(self.read(raw), (text, None, None))
        self.assertEqual(code_index.source_text(BIG5('訂單'), 'cp950'), '訂單')

    def test_user_defined_characters_keep_the_code_that_windows_gives_them(self):
        places = {'fa40': 0xe000, 'fa7e': 0xe03e, 'faa1': 0xe03f, 'fefe': 0xe310, '8e40': 0xe311, 'a0fe': 0xeeb7, '8140': 0xeeb8, '8dfe': 0xf6b0,
                  'c7fd': 0xf7aa, 'c840': 0xf7ac, 'c8fe': 0xf848}
        for pair, code in places.items():
            text, line, note = self.read(BIG5('客戶名稱')+bytes.fromhex(pair)+BIG5('單'))
            self.assertEqual((text, line), ('客戶名稱'+chr(code)+'單', 1), pair)
            self.assertIn('有 1 個造字或無法辨識的字元', note)

    def test_a_pair_takes_its_second_byte_along_and_nothing_else(self):
        for raw, text in ((b'\xfa}}', '\ue03d}'), (b"\xfa\\'", "\ue01c'"), (b'\xfa\xa1\xa4\xa4', '\ue03f中'),
                          (b"\xad'", "\ufffd'"), (b'\xad\r\n', '\ufffd\r\n'), (b'\xad }', '\ufffd }'), (b'\xa3\xc0!', '\ufffd!'), (b'\x80\xff!', '\ufffd\ufffd!')):
            self.assertEqual(self.read(BIG5('{ 客戶名稱')+raw)[0], '{ 客戶名稱'+text, raw)

    def test_a_stray_control_character_is_a_blank(self):
        # Delphi itself writes one into the units that it makes from a type library.
        text, line, note = self.read(b'unit ADODB_TLB;\r\n// C:\\WINDOWS\\HELP\\ado270.chm\0\r\n'+BIG5('// 說明')+b'\r\ninterface')
        self.assertEqual((text, line), ('unit ADODB_TLB;\r\n// C:\\WINDOWS\\HELP\\ado270.chm\ufffd\r\n// 說明\r\ninterface', 2))
        self.assertIn('第 2 行有 1 個', note)

    def test_a_control_character_never_makes_another_name(self):
        for mark in '\0\x01\x08\x0e\x1a\x1b\x1c\x1f\x7f\x80\x9f':
            self.assertEqual(self.read(f'FROM LOT{mark}HIST'.encode())[:2], ('FROM LOT\ufffdHIST', 1), ascii(mark))
            self.assertEqual(self.read(f'FROM LOT {mark} HIST'.encode())[0], 'FROM LOT   HIST', ascii(mark))

    def test_the_end_mark_of_dos_is_no_damage(self):
        for tail, want in (('\x1a', ' '), ('\r\n\x1a', '\r\n '), ('\x1a\r\n\x1a\x1a\0\0', ' \r\n    ')):
            self.assertEqual(self.read(f'DELETE FROM LOT_T{tail}'.encode()), ('DELETE FROM LOT_T'+want, None, None), ascii(tail))
        self.assertEqual(self.read(b'FROM LOT\x1aHIST\nFROM LOT_T\x1a')[:2], ('FROM LOT\ufffdHIST\nFROM LOT_T ', 1))

    def test_utf8_stays_utf8_when_one_character_is_broken(self):
        for raw, text in (('// 查詢批號'.encode()+b'\xe5\x8f\n// '+'狀態'.encode(), '// 查詢批號\ufffd\n// 狀態'),
                          (b'// \xb8\xad |\n'+'// 查詢批號狀態'.encode(), '// \ufffd\ufffd |\n// 查詢批號狀態'),       # the end of a character, and a word in Big5
                          (b'\xef\xbb\xbf'+b'class Lot { } // \xe5\x8f', 'class Lot { } // \ufffd'),
                          (b'\xef\xbb\xbf'+b'class Lot { } // \xe5\xa4', 'class Lot { } // \ufffd'),
                          ('// não é a função'.encode()+b' \xe9 !', '// não é a função \ufffd !')):
            self.assertEqual(self.read(raw)[:2], (text, 1))

    def test_lines_of_two_encodings_in_one_file(self):
        big, utf = BIG5('// 查詢批號狀態\n'), '{客戶名稱}\n'.encode()
        self.assertEqual(self.read(big*5+utf+EUDC), ('// 查詢批號狀態\n'*5+'{客戶名稱}\n\ue000', 7, '第 7 行有 1 個造字或無法辨識的字元，其餘內容照常建卡。'))
        self.assertEqual(self.read(utf*5+big), ('{客戶名稱}\n'*5+'// 查詢批號狀態\n', None, None))
        self.assertEqual(self.read(BIG5('// 工單名稱資料\n')*6+utf*5+EUDC)[0], '// 工單名稱資料\n'*6+'{客戶名稱}\n'*5+'\ue000')
        # Two bytes alone can be a character of both.
        self.assertEqual(self.read(big+b"'\xc4\xa1'\n"+EUDC)[0], "// 查詢批號狀態\n'纂'\n\ue000")

    def test_other_encodings_keep_every_character_of_the_program(self):
        texts = {'cp1252': "{ não é} x := 'ATENÇÃO'; // número é", 'cp1251': "{ отчёт} x := 'ЗАКАЗ'; // номер ", 'gbk': "{ 查询批号状态为空时返回全部记录} x := '请先保存'; // 确认",
                 'cp949': "{ 한국어 주석 처리 확인 현재 화면} x := '하나'; // 확인 필요", 'cp932': "{ 番号を検索する } x := '確認'; // 登録"}
        for encoding, text in texts.items():
            read, line, note = self.read(text.encode(encoding))
            plain = re.sub(r'[^\x00-\x7f]', '', text)
            if encoding != 'cp932':         # half of its characters end in a letter, which stays as well
                self.assertEqual(read.replace('\ufffd', ''), plain, encoding)
            self.assertIn("x := '", read)
            self.assertIn('檔案不是 UTF-8 或 Big5', note)
        self.assertEqual(self.read('// número'.encode('cp1252'))[0], '// n\ufffdmero')       # a user-defined character, were there any Chinese
        self.assertEqual(self.read('º café'.encode('cp1252')+b'\x81', 'cp1252')[0], 'º café\ufffd')

    def test_a_file_with_hardly_any_chinese(self):
        for raw, text in ((BIG5("'客")+b"\xab'", "'客\ufffd'"), (BIG5("'客")+EUDC+b"'", "'客\ue000'"), (BIG5("'客戶名")+b"\xad' \xff", "'客戶名\ufffd' \ufffd")):
            self.assertEqual(self.read(raw)[:2], (text, 1))

    def test_lines_of_symbols_do_not_speak_against_big5(self):
        text = '// '+'═'*70+'\n// 客戶'
        for line in (b'\xa2\xa4', b'\xf9\xf9'):          # the same symbol has two places
            self.assertEqual(self.read(b'// '+line*70+BIG5('\n// 客戶')+b'\xc8\xfe')[0], text+'\uf848')

    def test_what_is_no_text_is_still_refused(self):
        dice = random.Random(1)
        for raw in (b'TPF0\x07TfrmLot', b'\xff\n\x00TFRMLOT\x000\x10\x40\x00\x00\x00TPF0', b'\xff\n\x00TFRMLOT\x000\x10\x40\x00\x00\x00TPF0'+b'text '*900, b'\0\1\0', bytes(900), bytes(dice.randrange(256) for _ in range(4000)), 'x := 1;'.encode('utf-16-le')):
            with self.assertRaises(ValueError):
                source_bytes.read(raw, 'cp950')
        with self.assertRaises(LookupError):
            source_bytes.read(b'x', 'no such encoding')

    def test_line_numbers_are_those_of_the_editor(self):
        for end in (b'\n', b'\r\n', b'\r'):
            raw = end.join([BIG5('// 客戶'), b'x', BIG5('// 名稱')+EUDC, b'y', BIG5("'單")+b"\xad'", EUDC, EUDC])
            self.assertEqual(self.read(raw)[1:], (3, '第 3、5、6 行等 4 行有 4 個造字或無法辨識的字元，其餘內容照常建卡。'))
            self.assertEqual(self.read(raw[:-len(end+EUDC)])[1:], (3, '第 3、5、6 行有 3 個造字或無法辨識的字元，其餘內容照常建卡。'))
        # Python alone ends a line at these. Every line number behind them was one too high.
        text = self.read('a\fb\vc\x1cd\x1de\x1ef\x85g\u2028h\u2029i\nj\n'.encode())[0]
        self.assertEqual(text.splitlines(), ['a b c\ufffdd\ufffde\ufffdf g h i', 'j'])

    def test_a_file_whose_lines_end_with_form_feeds(self):
        form = "object frmLot: TfrmLot\n  object Q: TQuery\n    SQL.Strings = (\n      'SELECT * FROM FORM_T')\n  end\nend\n"
        for feed in '\f\v':
            self.assertEqual(self.read(form.replace('\n', feed, 4).encode()), (form, None, None))
            self.assertEqual(self.read(feed.join(['', '// 客戶', '', '']).encode('cp950')+EUDC)[1:], (4, '第 4 行有 1 個造字或無法辨識的字元，其餘內容照常建卡。'))
        self.assertEqual(self.read(form.replace('\n', '\f\n').encode())[0], form.replace('\n', ' \n'))        # a page for every line


class Cards(unittest.TestCase):
    def check(self, name, raw, want):
        r = build({name: raw})
        self.assertEqual(tables(r), want, raw)
        return [(g['start_line'], g['reason']) for g in r['gap']]

    def both(self, note, sql='SELECT LOT_ID FROM LOT_T'):
        """The same damage in a comment of every language, or in its SQL."""
        fill = lambda text, a, b: text.replace('%s', '\x01', 1).replace('%s', '\x02', 1).encode().replace(b'\x01', a).replace(b'\x02', b)
        sql = sql if isinstance(sql, bytes) else BIG5(sql)
        yield 'uLot.pas', fill(PAS, b'{'+note+b'}', sql.replace(b"'", b"''"))
        yield 'P.sql', fill(SQL, b'/*'+note+b'*/', sql)
        if polyglot.ROSLYN.is_file():
            yield 'Lot.cs', fill(CS, b'/*'+note+b'*/', sql.replace(b'"', b'\\"'))

    def test_a_damaged_comment_hides_nothing(self):
        for note in (BIG5('客戶')+EUDC, BIG5('客戶名')[:-1]+b' ', BIG5('客戶')+b'\xfa}', b'\xff', b'\0', BIG5('客戶\n查詢批')+b'\xb8\n', 'número é'.encode('cp1252'), '请确认'.encode('gbk'), '查詢批號'.encode()+b'\xe5'):
            for name, raw in self.both(note):
                gaps = self.check(name, raw, [('A' if name != 'P.sql' else 'P_A', 'LOT_T'), ('B' if name != 'P.sql' else 'P_B', 'NEXT_T')])
                self.assertEqual(len([g for g in gaps if '建卡' in g[1]]), 1, (name, note, gaps))

    def test_damage_inside_sql(self):
        for sql in ("SELECT LOT_ID AS 批號%s, QTY FROM LOT_T", "SELECT 批%s號 FROM LOT_T", "SELECT LOT_ID FROM LOT_T WHERE NAME='客戶%s'", "SELECT 批%s.LOT_ID FROM LOT_T 批%s"):
            for mark in (EUDC, b'\xa3\xc0'):
                for name, raw in self.both(b'', b''.join(x for part in re.split('(%s)', sql) for x in [mark if part == '%s' else BIG5(part)])):
                    self.check(name, raw, [('A' if name != 'P.sql' else 'P_A', 'LOT_T'), ('B' if name != 'P.sql' else 'P_B', 'NEXT_T')])

    def test_a_table_name_is_whole_or_unknown(self):
        for sql in ("SELECT X FROM T_%sABC", "SELECT X FROM 批號%s WHERE X=1", "SELECT X FROM MES.批%s號", 'SELECT X FROM "批%s號"', "SELECT A.X FROM LOT_T A, 批%s B WHERE A.X=B.X"):
            pure = sql.replace('%s', '\ue000')
            name_ = re.search(r'FROM (?:LOT_T A, )?(\S+)', pure)[1]
            for mark, known in ((EUDC, [name_]), (b'\xa3\xc0', [])):
                raw_sql = b''.join(mark if part == '%s' else BIG5(part) for part in re.split('(%s)', sql))
                for name, raw in self.both(BIG5('客戶名稱'), raw_sql):
                    a, b = ('P_A', 'P_B') if name == 'P.sql' else ('A', 'B')
                    want = sorted([(a, x) for x in known+['LOT_T']*('LOT_T' in sql)]+[(b, 'NEXT_T')])
                    gaps = self.check(name, raw, want)
                    if not known and 'LOT_T' not in sql:
                        self.assertTrue([g for g in gaps if '建卡' not in g[1]], (name, sql))

        trigger = 'CREATE OR REPLACE TRIGGER TRG_A BEFORE INSERT ON %s FOR EACH ROW\nBEGIN\n  DELETE FROM NEXT_T;\nEND;\n/\n'
        for name, want in ((b'T_A', ['T_A']), (b'T_'+EUDC, ['T_\ue000']), (b'T_\xa3\xc0', []), (b'"T_\xa3\xc0"', [])):
            raw = BIG5('-- 客戶名稱\n')+trigger.encode().replace(b'%s', name)
            self.check('T.sql', raw, sorted(('TRG_A', x) for x in ['NEXT_T', *want]))

    def test_a_control_character_inside_a_table_name(self):
        """0x08, 0x1A, 0x1B and 0x7F in three languages are the twelve cases that the second review of PR #2 added."""
        for mark in b'\0\x01\x08\x1a\x1b\x1c\x7f':
            for name, raw in self.both(BIG5('客戶名稱'), b'SELECT X FROM MES.LOT'+bytes([mark])+b'HIST'):
                with self.subTest(byte=hex(mark), file=name):
                    gaps = self.check(name, raw, [('P_B' if name == 'P.sql' else 'B', 'NEXT_T')])
                    self.assertTrue([g for g in gaps if '建卡' in g[1]])
                    self.assertTrue([g for g in gaps if '建卡' not in g[1]])

    def test_what_nobody_sees_inside_a_table_name(self):
        for mark in '\u200b\xad\ufeff':
            for table, known in (('MES.LOT%sHIST', []), ('MES%s.LOT', []), ('"LOT%sHIST"', []), ('LOT_T%s', ['LOT_T'])):
                for name, raw in self.both('客戶'.encode(), f'SELECT X FROM {table % mark} WHERE X=1'.encode()):
                    with self.subTest(mark=ascii(mark), table=table, file=name):
                        a, b = ('P_A', 'P_B') if name == 'P.sql' else ('A', 'B')
                        self.check(name, raw, [(a, x) for x in known]+[(b, 'NEXT_T')])
            trigger = f'CREATE OR REPLACE TRIGGER TRG_A BEFORE INSERT ON "T_{mark}A" FOR EACH ROW\nBEGIN\n  DELETE FROM NEXT_T;\nEND;\n/\n'
            self.check('T.sql', trigger.encode(), [('TRG_A', 'NEXT_T')])

    def test_files_put_together_keep_every_routine(self):
        for mark in ('\ufeff', '\x1a'):
            text = SQL.replace('%s', '', 1).replace('%s', 'SELECT LOT_ID FROM LOT_T').replace('CREATE OR REPLACE PROCEDURE P_B', mark+'CREATE OR REPLACE PROCEDURE P_B')
            self.assertEqual(tables(build({'P.sql': text.encode()})), [('P_A', 'LOT_T'), ('P_B', 'NEXT_T')], ascii(mark))

    def test_forms_and_settings(self):
        form = BIG5("object frmLot: TfrmLot\n  Caption = '客戶")+EUDC+b"'\n  object Q: TQuery\n    SQL.Strings = (\n      'SELECT * FROM FORM_T')\n  end\nend\n"
        unit = PAS.replace("  %s\n  Q.SQL.Text := '%s';\n", '').encode()
        r = build({'uLot.pas': unit, 'uLot.dfm': form, 'app.ini': b'[DB]\nServer=x '+BIG5('主機')+EUDC+b'\n'})
        self.assertIn(('A', 'FORM_T'), tables(r))
        self.assertEqual(sorted(g['path'] for g in r['gap'] if '建卡' in g['reason']), ['app.ini', 'uLot.dfm'])

    def test_binary_files_are_reported(self):
        r = build({'uLot.pas': PAS.replace('%s', '').encode(), 'uBad.pas': bytes(500), 'uBad.dfm': b'TPF0\x07TfrmLot'})
        self.assertEqual(sorted(g['path'] for g in r['gap'] if '沒有可讀的文字' in g['reason']), ['uBad.dfm', 'uBad.pas'])

    def test_separators_inside_a_line_move_nothing(self):
        # Studio counts the lines of every file twice. A difference stopped the whole analysis.
        text = PAS.replace('%s', "ShowMessage('a\x1cb\x1dc'); {\f}", 1).replace('%s', 'SELECT LOT_ID FROM LOT_T')
        r = build({'uLot.pas': text.encode()})
        self.assertEqual({c['name'].split('.')[-1]: next(v['start_line'] for v in r['evidence'] if v['id'] == c['evidence_id']) for c in r['cards'] if c['type'] == 'CODE'}, {'A': 10, 'B': 16})
        self.assertEqual([v['snippet'].split('\n')[0] for v in r['evidence'] if v['start_line'] == 16], ['procedure TfrmLot.B;'])
        for src, sql in ((source_bytes.read(text.encode(), 'cp950')[0], False), (source_bytes.read(b"x := 'a\x1cb';\nbegin\fend;\n", 'cp950')[0], True)):
            lines, *groups = source_audit.classify(src, src, sql)
            self.assertEqual(sum(map(len, groups[:4])), len(src.splitlines()))

    def test_sources_tell_the_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'a.sql').write_bytes(b'SELECT 1 FROM DUAL;\n-- '+BIG5('客戶')+EUDC+b'\n')
            files, _, gaps, _ = intelligence.sources(Path(tmp), None, 'cp950')
        self.assertEqual(files['a.sql'], 'SELECT 1 FROM DUAL;\n-- 客戶\ue000\n')
        self.assertEqual([(g['path'], g['start'], g['reason']) for g in gaps], [('a.sql', 2, '第 2 行有 1 個造字或無法辨識的字元，其餘內容照常建卡。')])


if __name__ == '__main__':
    unittest.main()
