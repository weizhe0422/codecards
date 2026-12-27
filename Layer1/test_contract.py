from pathlib import Path
import json
import shutil
import sqlite3
import tempfile
import unittest

from build_cards import compile_cards, HOME
from card_contract import validate, schema


class ContractTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.src=self.root/'src'
        shutil.copytree(HOME/'example',self.src)
        self.cfg=json.loads((HOME/'pilot.json').read_text(encoding='utf8'))

    def run_build(self, name='out'):
        dest=self.root/name
        conf=self.root/'config.json'
        conf.write_text(json.dumps(self.cfg),encoding='utf8')
        compile_cards(self.src,conf,dest)
        doc=json.loads((dest/'layer1.json').read_text(encoding='utf8'))
        self.assertTrue(validate(doc))
        return doc

    def test_snapshot_stability(self):
        a=self.run_build()
        self.assertEqual(a,self.run_build('same'))
        self.cfg['revision']='new'
        b=self.run_build('new')
        self.assertEqual([c['match_key'] for c in a['cards']],[c['match_key'] for c in b['cards']])
        self.assertFalse(set(c['uid'] for c in a['cards']) & set(c['uid'] for c in b['cards']))

    def test_scope(self):
        a=self.run_build()
        for key in ('fab','environment','system','db_service'):
            old=self.cfg.get(key)
            self.cfg[key]='OTHER'
            b=self.run_build(key)
            self.assertFalse({c['match_key'] for c in a['cards']} & {c['match_key'] for c in b['cards']})
            self.cfg[key]=old

    def test_adding_non_related_method(self):
        a=self.run_build()
        shutil.copyfile(HOME/'BridgeDemo.pas',self.src/'BridgeDemo.pas')
        b=self.run_build('second')
        old=next(c for c in a['cards'] if c['name']=='PKG_BOOK.RESERVE')
        new=next(c for c in b['cards'] if c['name']==old['name'])
        self.assertNotEqual(old['id'],new['id'])
        self.assertEqual(old['match_key'],new['match_key'])

    def test_evidence_and_destinations(self):
        d=self.run_build()
        v={e['id']:e for e in d['evidence']}
        for e in v.values():
            lines=(self.src/e['path']).read_text(encoding='utf8').splitlines()
            self.assertEqual('\n'.join(lines[e['start_line']-1:e['end_line']]),e['snippet'])
        self.assertEqual({x['evidence_id'] for k in ('cards','edge','binding') for x in d[k]},set(v))
        self.assertEqual(next(x for x in d['edge'] if x['kind']=='DB_CALL')['resolution'],'CANDIDATE')
        d['cards'].reverse()
        self.assertTrue(validate(d))

    def test_reject_dangling_items(self):
        d=self.run_build()
        for group,k,bad in [('cards','uid','0'*64),('edge','src','D01'),('edge','dst','X0'),
                            ('edge','kind','RAISES'),('cards','evidence_id','X1'),
                            ('binding','target','E01'),('evidence','end_line',1)]:
            with self.subTest(group=group,key=k):
                item=d[group][0]
                old=item[k]
                item[k]=bad
                with self.assertRaises(ValueError):
                    validate(d)
                item[k]=old

    def test_reject_wrong_subtype(self):
        d=self.run_build()
        d['cards'][0]['fields']['error_number']=-20042
        with self.assertRaises(ValueError):
            validate(d)

    def test_sqlite_export(self):
        d=self.run_build()
        conn=sqlite3.connect(self.root/'out'/'cards.sqlite')
        self.addCleanup(conn.close)
        self.assertFalse(conn.execute('PRAGMA foreign_key_check').fetchall())
        self.assertEqual(dict(conn.execute('select id,uid from card_record')),
                         {c['id']:c['uid'] for c in d['cards']})
        self.assertEqual(conn.execute('select * from card_contract').fetchone(),(d['schema_version'],d['engine']))
        self.assertEqual(json.loads((self.root/'out'/'layer1.schema.json').read_text(encoding='utf8')),schema())

    def test_html_text_safety(self):
        path=self.src/'PKG_BOOK.pkb'
        text=path.read_text(encoding='utf8').replace('E042','</script><div>&')
        path.write_text(text,encoding='utf8')
        d=self.run_build()
        html=(self.root/'out'/'Cards.html').read_text(encoding='utf8')
        self.assertNotIn('</script><div>&',html)
        self.assertEqual(json.loads(html.split('id="data" type="application/json">')[1].split('</script>')[0]),d)

    def test_separate_services_and_operations(self):
        shutil.copyfile(HOME/'BridgeDemo.pas',self.src/'BridgeDemo.pas')
        self.cfg['patterns']=json.loads((HOME/'patterns.example.json').read_text(encoding='utf8'))
        d=self.run_build()
        refs=[c['id'] for c in d['cards'] if c['name']=='BOOK_INVENTORY']
        self.assertEqual(len(refs),2)
        for r in refs:
            self.assertEqual({e['kind'] for e in d['edge'] if e['dst']==r},{'READS','UPDATES'})
        self.assertEqual(len(d['sql_calls']),2)
        self.assertTrue(d['gap'])
