import unittest
from unittest.mock import patch
from task_context import retrieve
from context_optimizer import encoded

def rec(n):
    return dict(path=str(n),sha256='a'*64,start_line=1,end_line=2,source='x'*600)
class TaskContext(unittest.TestCase):
    def run_pack(self,packs,queries=('a','b'),budget=1024):
        with patch('task_context.verify_identity'),patch('task_context.source_pack',side_effect=packs):
            return retrieve('.', 'db',queries,budget)
    def test_pages(self):
        r=self.run_pack([dict(query='a',records=[rec(1),rec(2)],truncated=False),dict(query='b',records=[rec(3)],truncated=False)])
        self.assertEqual(len(r['pages']),3)
        self.assertTrue(all(len(encoded(p))<=1024 for p in r['pages']))
        self.assertEqual([p['records'][0]['path'] for p in r['pages']],['1','3','2'])
    def test_dedup(self):
        p=dict(query='a',records=[rec(1)],truncated=False)
        self.assertEqual(len(self.run_pack([p,p])['pages']),1)
    def test_missing(self):
        r=self.run_pack([dict(query='a',records=[],truncated=False),dict(query='b',records=[],truncated=True)])
        self.assertEqual(r['missing'],['a','b']); self.assertEqual(r['limited'],['b'])
    def test_oversized(self):
        p=dict(query='a',records=[dict(rec(1),source='x'*2000)],truncated=False)
        self.assertEqual(self.run_pack([p],('a',))['oversized_records'],1)
    def test_invalid(self):
        with self.assertRaises(ValueError): retrieve('.', 'db', [''])
    def test_stale(self):
        with patch('task_context.verify_identity'),patch('task_context.source_pack',side_effect=ValueError('STALE_INDEX')):
            with self.assertRaises(ValueError): retrieve('.', 'db',['a'])
