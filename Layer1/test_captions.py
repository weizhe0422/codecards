"""Somebody who only knows what a button says finds its method, and the place in the form that says so.

The eight ways to write a caption and the separation of neighbours come from the review of PR #3 and PR #4.
"""
import importlib.util
import random
import re
import unittest
from pathlib import Path

import dfm
from test_form_sql import a, build, data, form, pas

CHECK = Path(__file__).resolve().parents[1]/'tools'/'check_captions.py'
ZH, EN = '查詢批號', 'Release Hold'
METHODS = ('One', 'Two', 'Three')


def codes(text, form='#%d'):
    return ''.join(form % ord(c) for c in text)


WAYS = [('quoted English', EN, f"'{EN}'"), ('quoted Chinese', ZH, f"'{ZH}'"),
        ('decimal codes', ZH, codes(ZH)), ('English in codes', EN, codes(EN)),
        ('hexadecimal codes', ZH, codes(ZH, '#$%04X')), ('quoted and codes', ZH, "'查詢'"+codes('批號')),
        ('codes on two rows', ZH, codes('查詢')+' +\n      '+codes('批號')), ('quoted on two rows', EN, "'Release ' +\n      'Hold'")]


def unit():
    return pas('\n'.join(f'procedure TfrmLot.{n}(Sender: TObject);\nbegin\n  Close;\nend;' for n in METHODS),
               methods='\n    '.join(f'procedure {n}(Sender: TObject);' for n in METHODS))


def button(caption, event='OnClick = One', name='Button1: '):
    return f'  object {name}TButton\n    Caption = {caption}\n    {event}\n  end'


def read(text):
    """(caption, its rows as they are in the file, the other rows of the component) for every component with a caption."""
    lines = text.split('\n')
    return [(text, '\n'.join(lines[first-1:last]), [lines[n-1].strip() for n in rows]) for text, first, last, rows in dfm.captions(lines)]


class Forms(unittest.TestCase):
    def links(self, *parts, bound=None, text=None):
        """Every caption that reaches a method. BOUND is the number of events that have one."""
        doc = build({'uLot.pas': unit(), 'uLot.dfm': text or form('\n'.join(parts))})
        name = {c['id']: c['name'].rpartition('.')[2] for c in doc['cards']}
        place = {e['id']: (e['path'], e['start_line'], e['snippet'].strip()) for e in doc['evidence']}
        if bound is not None:
            self.assertEqual(len(doc['binding']), bound)
        events = {(b['target'], b['evidence_id']) for b in doc['binding']}
        for label in doc['ui_label']:       # the evidence is the row that binds this very method
            self.assertIn((label['target'], label['evidence_id']), events)
            self.assertRegex(place[label['evidence_id']][2], rf"^On\w+ = {name[label['target']]}$")
        return sorted((x['caption'], name[x['target']]) for x in doc['ui_label'])

    def test_ways_to_write_a_caption(self):
        for way, text, value in WAYS:
            with self.subTest(way):
                self.assertEqual(read(form(button(value))), [(text, '    Caption = '+value, ['OnClick = One'])])
                self.assertEqual(self.links(button(value), bound=1), [(text, 'One')])
        for value, text in (("'Owner''s Choice'", "Owner's Choice"), ("'A + B' +\n      ' + #13 end'", 'A + B + #13 end'),
                            ('\n      '+codes('查詢')+' +\n      '+codes('批號'), ZH), ("#55362 +\n      #57271'A'", '\U00020BB7A'),
                            (codes('查詢')+"'(&Q)...'", '查詢(&Q)...')):
            self.assertEqual(self.links(button(value), bound=1), [(text, 'One')], value)

    def test_the_rows_of_the_file(self):
        """Line ends of Windows, a mark in front of the file and a picture between do not move a row."""
        text = form("  Caption = #25209 +\n    #34399\n  OnCreate = One\n  object Button1: TBitBtn\n    Caption = #26597#35426\n"
                    "    Glyph.Data = {\n      36030000424D\n      3603}\n    OnClick = Two\n  end")
        lines = text.split('\n')
        for caption, first, last, rows in dfm.captions(lines):
            self.assertIn(codes(caption[0]), lines[first-1])
            self.assertEqual((last-first, lines[rows[-1]-1].strip()), (1, 'OnCreate = One') if caption == '批號' else (0, 'OnClick = Two'))
        for whole in (text, '\ufeff'+text, text.replace('\n', '\r\n')):
            self.assertEqual(self.links(text=whole, bound=2), [('批號', 'One'), ('查詢', 'Two')])

    def test_a_short_word_that_is_stretched(self):
        for value in ("#26597'  '#35426", '#26597#12288#35426', '#26597#13#10#35426', "#26597#13#35426", "'查 詢'"):
            self.assertEqual(self.links(button(value)), [('查詢', 'One')], value)
        self.assertEqual(self.links(button("'Release'#13#10'Hold'")), [(EN, 'One')])
        self.assertEqual(self.links(button("'Save  as'")), [('Save  as', 'One')])

    def test_no_row_of_the_next_property(self):
        for value, links in (("\n    Hint = 'wrong'", []), ("''\n    Hint = 'wrong'", []), ("#26597#35426 +\n    Hint = 'wrong'", [('查詢', 'One')]),
                             ("clRed\n    Hint = 'wrong'", []), ("\n    Tag = 5", [])):
            self.assertEqual(self.links(button(value), bound=1), links, value)
        # The component ends where the text should go on.
        torn = "  object Button1: TButton\n    OnClick = One\n    Caption = #26597#35426 +\n  end"
        self.assertEqual(self.links(torn, button("'Two'", 'OnClick = Two', 'Button2: '), bound=2), [('Two', 'Two'), ('查詢', 'One')])

    def test_parent_neighbour_and_button_without_event(self):
        """The case of the review: an event in front of its caption, one behind it, a parent and a button that do nothing."""
        panel = '''  object Panel1: TPanel
    Caption = 'Panel'
    object Button1: TButton
      OnClick = One
      Caption = #26597#35426 +
        #25209#34399
    end
    object Button2: TButton
      Caption = 'Owner''s Choice'
      OnClick = Two
    end
    object Button3: TButton
      Caption = 'Unbound'
    end
  end'''
        self.assertEqual(self.links(panel, bound=2), [("Owner's Choice", 'Two'), (ZH, 'One')])

    def test_nobody_inherits_a_caption(self):
        """A child without a caption does not get the one of its parent, and a parent not the one of its child."""
        nested = '''  object Panel1: TPanel
    Caption = #25209#34399
    %s
    object Button1: TButton
      %s
      %s
    end
  end'''
        self.assertEqual(self.links(nested % ('OnClick = Two', 'TabOrder = 0', 'OnClick = One'), bound=2), [('批號', 'Two')])
        self.assertEqual(self.links(nested % ('OnClick = Two', 'Caption = #26597', 'TabOrder = 0'), bound=1), [('批號', 'Two')])
        self.assertEqual(self.links(nested % ('TabOrder = 0', 'Caption = #26597', 'OnClick = One'), bound=1), [('查', 'One')])
        self.assertEqual(self.links(nested % ('OnEnter = Three', 'Caption = #26597', 'OnClick = One'), bound=2), [('批號', 'Three'), ('查', 'One')])
        behind = nested.replace('    end\n', '    end\n    OnClick = Two\n')
        self.assertEqual(self.links(behind % ('TabOrder = 0', 'TabOrder = 0', 'OnClick = One'), bound=2), [('批號', 'Two')])
        # The form itself: its title belongs to its own events.
        whole = form("  Caption = #25209#34399\n  OnCreate = Three\n"+button(codes('查詢')))
        self.assertEqual(self.links(text=whole, bound=2), [('批號', 'Three'), ('查詢', 'One')])
        for name in ('Label1: ', ''):       # a component can be without a name
            whole = form(f"  Caption = #25209#34399\n  OnCreate = Three\n  object {name}TLabel\n    Caption = #26597\n  end")
            self.assertEqual(self.links(text=whole, bound=1), [('批號', 'Three')])

    def test_columns_and_parts(self):
        """A column of a grid has a caption and no event. The caption of a part is not the one of the component."""
        grid = '''  object Grid1: TListView
    %sColumns = <
      item
        Caption = #24207#34399
      end
      item [1]
        Caption = 'ID'
      end>
    EditLabel.Caption = 'Part'
    OnDblClick = One
  end'''
        self.assertEqual(self.links(grid % '', bound=1), [])
        named = grid % 'Caption = #28165#21934\n    '
        self.assertEqual(self.links(named, bound=1), [('清單', 'One')])
        self.assertEqual([caption for caption, *_ in read(form(named))], ['清單'])

    def test_events_without_a_method(self):
        self.assertEqual(self.links(button(codes(ZH), 'OnClick = nil'), button(codes(ZH), 'OnClick = Nobody', 'Button2: '), bound=0), [])
        two = button(codes('查詢'), 'OnClick = One\n    OnEnter = Two')
        self.assertEqual(self.links(two, bound=2), [('查詢', 'One'), ('查詢', 'Two')])

    def test_unusual_forms(self):
        flat = form(button(codes(ZH))).replace('\n    ', '\n').replace('\n  ', '\n')
        self.assertEqual(self.links(text=flat, bound=1), [(ZH, 'One')])
        self.assertEqual(self.links(text=form(button(codes(ZH))).replace('  ', '\t'), bound=1), [(ZH, 'One')])
        self.assertEqual(self.links(button(codes(ZH), name=''), bound=1), [(ZH, 'One')])        # a component without a name
        child = form(f'  inherited Button1: TButton [0]\n    Caption = {codes(ZH)}\n    OnClick = One\n  end', kind='inherited')
        self.assertEqual(self.links(text=child, bound=1), [(ZH, 'One')])

    @unittest.skipUnless(CHECK.is_file(), 'tools/check_captions.py is not part of an installation')
    def test_random_forms_against_a_second_reader(self):
        """tools/check_captions.py reads forms by tokens and a grammar. Both readers give every caption to the same component."""
        spec = importlib.util.spec_from_file_location('check_captions', CHECK)
        check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(check)
        rnd = random.Random(5)
        pick = rnd.choice

        def written(text, pad):
            """One of the ways in which Delphi, a converter or a person writes a text."""
            rows, row, quoted = [], '', False
            for c in text:
                plain = ' ' <= c < '\x7f' and c != "'" and rnd.random() < .8
                row += "'"*(plain != quoted)+(c if plain else ''.join(pick(('#%d', '#$%X')) % (c16[0]+256*c16[1])
                                                                      for c16 in zip(*[iter(c.encode('utf-16-le'))]*2)))
                quoted = plain
                if rnd.random() < .15:
                    rows.append(row+"'"*quoted)
                    row, quoted = '', False
            rows += [row+"'"*quoted] if row or not rows else []
            rows = [r or "''" for r in rows]
            return ('\n'+pad if rnd.random() < .2 else '')+(' +\n'+pad).join(rows)

        def caption():
            return ''.join(pick('查詢批號機台ABab &+=\'()<>{}[]#:end\r\n\U00020BB7') for _ in range(rnd.randint(1, 9)))

        def component(depth, pad, root=False):
            head = pick(('object', 'object', 'inherited', 'inline'))+' '+('' if rnd.random() < .1 and not root else pick(('Button1', 'End1', 'Item', 'Caption'))+': ')
            rows = [pad+head+pick(('TButton', 'TPanel', 'TEnd'))+pick(('', ' [3]'))]
            for _ in range(rnd.randint(0, 5)):
                rows.append(pad+'  '+pick((
                    lambda: 'Caption = '+written(caption(), pad+'    '), lambda: f'OnClick = {pick(METHODS)}', lambda: 'OnEnter = nil',
                    lambda: 'EditLabel.Caption = '+written(caption(), pad+'    '), lambda: 'Hint = '+written(caption(), pad+'    '),
                    lambda: 'Data = {\n'+pad+'    0A0D27\n'+pad+'    FF}', lambda: 'Anchors = [akLeft, akTop]', lambda: 'Tag = -5',
                    lambda: 'Lines.Strings = (\n'+pad+'    '+written(caption(), pad+'      ')+'\n'+pad+"    'end')",
                    lambda: 'Columns = <\n'+''.join(f'{pad}    item{pick(("", " [1]"))}\n{pad}      Caption = {written(caption(), pad+"        ")}\n{pad}    end\n'
                                                   for _ in range(rnd.randint(1, 2)))+pad+'    >'))())
            rows += [component(depth+1, pad+'  ') for _ in range(rnd.randint(0, 3)) if depth < 3]
            return '\n'.join([*rows, pad+'end'])

        seen = 0
        for _ in range(600):
            text = component(0, '', root=True)+'\n'
            lines = text.split('\n')
            other = sorted((check.readable(c), sorted(row for _, row, _ in events)) for _, c, events in check.Reader(text).own if check.readable(c))
            mine = sorted((c, [n for n in rows if re.match(r' *On\w+ = (?!nil)', lines[n-1])]) for c, _, _, rows in dfm.captions(lines))
            self.assertEqual(ascii(mine), ascii(other), text)
            seen += len(mine)
        self.assertGreater(seen, 800)

    def test_sql_stays_as_it_was(self):
        for code in (codes('批號'), codes('批號', '#$%04X')):
            doc = build({'uLot.pas': pas(a('Q.Open;')), 'uLot.dfm': form(f"  object Q: TQuery\n    SQL.Strings = ('select * from '{code})\n  end")})
            self.assertEqual(data(doc), {('TFRMLOT.A', 'READS', '批號')})


if __name__ == '__main__':
    unittest.main()
