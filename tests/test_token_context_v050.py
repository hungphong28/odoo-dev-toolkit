import unittest,copy
from token_context_v050 import budget,delta,restore,compact,expand,accounting,digest
from test_native_context_adapter_v050 import NativeContextAdapterTest
class Test(unittest.TestCase):
    def setUp(self):
        f=NativeContextAdapterTest('test_codex'); f.setUp(); self.b=f.bundle; self.h=self.b['bundle_sha256']; self.scope=(f.project,f.task,f.commit)
    def test_budget(self):
        for p in ('codex','claude','antigravity'):
            self.assertTrue(budget(self.b,self.h,*self.scope,p,100,10,lambda _:90)['fits'])
            self.assertFalse(budget(self.b,self.h,*self.scope,p,100,10,lambda _:91)['fits'])
    def test_budget_invalid(self):
        with self.assertRaises(ValueError): budget(self.b,self.h,*self.scope,'codex',100,100,len)
    def test_delta(self):
        args=(self.h,self.h,*self.scope,self.scope[-1]); d=delta(self.b,self.b,*args)
        self.assertEqual(d['added'],{}); self.assertEqual(restore(self.b,d,*args),self.b)
    def test_delta_drift(self):
        args=(self.h,self.h,*self.scope,self.scope[-1]); d=delta(self.b,self.b,*args); d['metadata']['task']='other'
        with self.assertRaises(ValueError): restore(self.b,d,*args)
    def test_events(self):
        e=[{'decision':'retain PASS'},{'error':'FAIL'},{'decision':'retain PASS'}]; c=compact(e); self.assertEqual(len(c['pool']),2); self.assertEqual(expand(c,digest(e)),e)
    def test_event_drift(self):
        e=[{'gate':'PASS'},{'gate':'FAIL'}]; c=compact(e); c['order'].reverse()
        with self.assertRaises(ValueError): expand(c,digest(e))
    def test_usage(self):
        r=dict(provider='codex',execution_id='a'*64,execution_kind='LIVE',status='SUCCEEDED',usage=dict(input_tokens=10,output_tokens=2,cached_input_tokens=8)); s=copy.deepcopy(r); s['execution_id']='b'*64; s['usage']['cached_input_tokens']=None
        a=accounting([r,r,s]); self.assertEqual(a['executions'],2); self.assertEqual(a['providers']['codex']['unknown_cache_executions'],1)
    def test_usage_drift(self):
        r=dict(provider='codex',execution_id='a'*64,execution_kind='LIVE',status='SUCCEEDED',usage=dict(input_tokens=10,output_tokens=2)); s=copy.deepcopy(r); s['usage']['input_tokens']=11
        with self.assertRaises(ValueError): accounting([r,s])
