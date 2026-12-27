import sqlite3
import sys
from pathlib import Path
def lookup(dbfile, message):
    con=sqlite3.connect(dbfile.resolve().as_uri()+'?mode=ro',uri=True)
    try:
        sql=Path(__file__).with_suffix('.sql').read_text(encoding='utf8')
        return con.execute(sql,dict(message=message)).fetchall()
    finally:con.close()
if __name__=='__main__':
    for row in lookup(Path(sys.argv[1]),sys.argv[2]):
        print(*[value if value is not None else '-' for value in row],sep=' | ')
