import unittest
from types import SimpleNamespace
import run_release_tests as r
class ScopeTests(unittest.TestCase):
 def test_release_all(self):
  self.assertIsNone(r.scope_names('release'))
 def test_separation(self):
  for scope in ('installation','project'):
   names=r.scope_names(scope)
   self.assertTrue(names)
   self.assertNotIn('test_native_execution_v050.py',names)
   self.assertNotIn('test_project_controller_integration_v050.py',names)
   self.assertTrue(all((r.ROOT/'tests'/n).is_file() for n in names))
 def test_distinct(self):
  self.assertNotEqual(r.scope_names('installation'),r.scope_names('project'))
if __name__=='__main__': unittest.main()
