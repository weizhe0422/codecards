from test_source_bytes import Cards, BIG5, build, tables
import polyglot, source_bytes

assert polyglot.ROSLYN.is_file()
for target in [b'MES.LOT'+bytes([n])+b'HIST' for n in (0,1,8,11,12,26,27,28,31,127)]+[
    b'LOT@DB\x00PROD', b'MES\x00PROD.LOT', b'MES.\x00LOT', b'"MES"."LOT\x00HIST"', b'MES.LOT\0@DB', b'MES.LOT\x00HIST@DB1',
    b'MES.LOT\xffHIST', b'MES.LOT\x81\x40HIST', b'MES.LOT\x00HIST JOIN NEXT_REF ON 1=1']:
    sql=b'SELECT * FROM '+target
    print('probe',repr(target))
    for file, raw in Cards().both(BIG5('客戶名稱'),sql):
        doc=build({file:raw})
        print(file,tables(doc),[g['reason'] for g in doc['gap'] if '建卡' in g['reason']][:1])
