"""DFM line separators. Run against a checkout with Layer1 on PYTHONPATH."""
import unittest
from test_form_sql import form, pas, a
from test_legacy_sql import build, data


class FormBreaks(unittest.TestCase):
    def test_sql_lines(self):
        for separator in ('#13', '#$0D', '#10', '#13#10', '#13 +\n      #10'):
            for field, component, call in [('SQL.Strings', 'TQuery', 'Q.Open;'),
                                            ('CommandText', 'TADOCommand', 'Q.Execute;')]:
                for left, right in [('select * from LOT_T', 'WHERE ID=1'),
                                    ('select * -- next line', 'FROM LOT_T')]:
                    with self.subTest(separator=separator, field=field, first=left):
                        text = f"'{left}'{separator}'{right}'"
                        if field == 'SQL.Strings':
                            text = '(' + text + ')'
                        designer = form(f'  object Q: {component}\n    {field} = {text}\n  end')
                        result = build({'uLot.pas': pas(a(call)), 'uLot.dfm': designer})
                        self.assertEqual(data(result), {('TFRMLOT.A', 'READS', 'LOT_T')})


if __name__ == '__main__':
    unittest.main(verbosity=2)
