import unittest
from unittest.mock import patch
import test_p07_integrated as fixture
import project_live_cli_v050 as c
class MemoryEvents(unittest.TestCase):
 def test_intent_and_drift(self):
    f=fixture.Integrated(); f.setUp(); self.addCleanup(f.doCleanups)
    c.put(f.f.job/'grant.json',{'scope_sha256':f.f.h})
    with self.assertRaises(RuntimeError): c.lifecycle(f.f.p,'run','codex')
    paths=list(f.d.glob('memory-event-*.json')); self.assertEqual(len(paths),1)
    self.assertEqual(c.read(paths[0])['event'],'RUN_INTENT')
    paths[0].write_text('{}')
    with self.assertRaisesRegex(ValueError,'MEMORY_EVENT_DRIFT'): c.lifecycle(f.f.p,'resume','codex')
