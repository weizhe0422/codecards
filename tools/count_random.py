"""Count generated fixtures and the outcomes returned by check(). No assertions are changed.
Run with Python 3.13 on 9012601. The default CODECARDS_RANDOM is 120.
"""
import collections
import functools
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve()/'Layer1'))
import test_sql_random as t
stats = collections.defaultdict(collections.Counter)

def instrument(cls):
    original = cls.check

    @functools.wraps(original)
    def wrapped(self, *args):
        name = cls.__name__ + ('_' + args[0] if len(args)==2 else '')
        stats[name]['generated'] += 1
        accepted = original(self,*args)
        stats[name]['compared' if accepted else 'filtered'] += 1
        return accepted

    cls.check = wrapped

for cls in (t.Paths,t.SingleLines,t.Components):
    instrument(cls)
suite = unittest.defaultTestLoader.loadTestsFromModule(t)
run = unittest.TextTestRunner(verbosity=1).run(suite)
if not run.wasSuccessful():
    raise SystemExit(1)
print(json.dumps(dict(rounds=t.ROUNDS, program_groups=stats, recursion_checks=t.ROUNDS,
        string_function_cases=20*t.ROUNDS,
        generated_programs=sum(row['generated'] for row in stats.values())+t.ROUNDS,
        filtered_programs=sum(row['filtered'] for row in stats.values()),
        check_returned_true=sum(row['compared'] for row in stats.values())),indent=2))
