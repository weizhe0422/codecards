"""Test a possible guard in memory only, separately from the PR checkout and main test run."""
import re, unittest
from unittest.mock import patch
import source_bytes
import test_followup, test_source_bytes

cases=unittest.TestSuite()
for module in (test_followup.Control, test_source_bytes.Text, test_source_bytes.Cards):
    cases.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(module))
with patch.object(source_bytes,'_STRAY',re.compile(r'[\x00-\x08\x0e-\x1f\x7f]+')):
    print('LOCAL EXPERIMENT ONLY, changed _STRAY:',source_bytes._STRAY.pattern,flush=True)
    result=unittest.TextTestRunner(verbosity=2).run(cases)
    raise SystemExit(not result.wasSuccessful())
