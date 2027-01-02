"""Run the previous control cases and native parser tests without replacing any rules."""
import unittest
import source_bytes
import test_followup, test_source_bytes

cases=unittest.TestSuite()
for module in (test_followup.Control, test_source_bytes.Text, test_source_bytes.Cards):
    cases.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(module))
print('Unmodified _STRAY:',source_bytes._STRAY.pattern,flush=True)
result=unittest.TextTestRunner(verbosity=2).run(cases)
raise SystemExit(not result.wasSuccessful())
