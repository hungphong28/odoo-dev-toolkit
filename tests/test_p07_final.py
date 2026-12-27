import os,tempfile,unittest
from pathlib import Path
from p07_memory_v050 import *
class Final(unittest.TestCase):
 def test_identity(self): self.assertEqual(process_status(identity(os.getpid())),'IDENTITY_MATCH')
 def test_reuse(self):
    x=identity(os.getpid()); x['start_ticks']+=1; self.assertEqual(process_status(x),'IDENTITY_CHANGED')
 def test_unknown(self): self.assertEqual(process_status({'pid':-1}),'UNKNOWN')
 def test_layers(self):
    with self.assertRaises(ValueError): registry({})
 def test_drift(self):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'e'; p.write_text('a'); r=registry({k:[p] for k in LAYERS}); self.assertTrue(verify(r)); p.write_text('b'); self.assertFalse(verify(r))
