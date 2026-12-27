"""One-shot synthetic project live acceptance, not customer-source transport."""
import hashlib,json
from pathlib import Path
from project_runtime_v050 import scope_for
from native_approval_v050 import fingerprint
from native_runner_v050 import put,sha
from secure_context_bundle import digest
from native_context_adapter_v050 import prepare
from secure_context_bundle import prepare as prepare_bundle, context_digest

class SyntheticContext:

    def setUp(self):
        self.project = 'DEMO_PROJECT'
        self.task = 'delivery-cancel'
        self.commit = 'a' * 40
        self.provider = 'codex'
        self.task_text = 'Review cancellation logic.'
        record = {'path': 'fixture/models.py', 'sha256': 'b' * 64, 'start_line': 1, 'end_line': 2, 'source': 'def target():\n    return 42'}
        pages = [{'records': [record]}]
        snapshot = {'snapshot_verified': True, 'indexed_query_complete': True, 'external_transfer_authorized': False, 'commit': self.commit, 'graph_sha256': 'c' * 64, 'context_sha256': context_digest(pages), 'source_hashes': {record['path']: record['sha256']}, 'context': {'complete': True, 'source_verified': True, 'index_exhausted': True, 'external_transfer_authorized': False, 'pages': pages}}
        self.bundle = prepare_bundle(snapshot, self.project, self.task, ['fixture'])

    def args(self):
        return (self.bundle, self.provider, self.project, self.task, self.commit, self.bundle['bundle_sha256'])

    def make(self, budget=524288):
        return prepare(*self.args(), self.task_text, max_prompt_bytes=budget)
from native_context_binding_v050 import bind
from project_execution_contract_v050 import make_plan

def plan_for(provider):
    f=SyntheticContext(); f.setUp()
    try:
        f.provider=provider
        f.task_text='Synthetic read-only acceptance. Analyze inline target function. Return exactly MAX_PROJECT_RESULT 42. Do not use tools or files.'
        prepared=f.make(); args=(prepared,f.bundle,provider,f.project,f.task,f.commit,f.bundle['bundle_sha256'],prepared['scope_sha256'],f.task_text)
        b=bind(*args); h=b['scope_fingerprint']; criteria=['Return exactly MAX_PROJECT_RESULT 42']
        p=make_plan(b,h,args,criteria)
        s=scope_for(p,p['plan_sha256'],b,h,args,criteria)
        s.update(mode='PROJECT_SYNTHETIC_LIVE',integration_sha256=sha(Path(__file__)))
        return s,prepared['prompt']
    finally: pass

def execute(authority,store,journal,ledger,key,scope,prompt,job,invoke):
    actual,text=plan_for(scope['provider'])
    if scope!=actual or prompt!=text or hashlib.sha256(prompt.encode()).hexdigest()!=scope['prompt_sha256']: raise ValueError('scope drift')
    a=fingerprint(scope); authority.claim(key,scope)
    with journal.db: journal.db.execute('insert into attempts values (?,?,?,?,null)',(a,scope['task'],scope['provider'],'STARTED'))
    store.reserve(a,scope); released=False
    def release():
        nonlocal released
        if released: raise RuntimeError('duplicate release')
        store.start(a,scope); put(job/'model-release.json',dict(scope=scope,approval=a)); released=True
    record,response=invoke(release)
    if not released or record['provider']!=scope['provider'] or record['execution_kind']!='LIVE' or record['status']!='SUCCEEDED' or record['workspace_kind']!='SYNTHETIC' or record['workspace_write'] is not False or record['api_key_mode'] is not False: raise ValueError('invalid native result')
    passed=response.strip()=='MAX_PROJECT_RESULT 42'
    record=dict(record,business_status='PASSED' if passed else 'FAILED'); ledger.ingest(record)
    put(job/'record.json',record); put(job/'response.json',{'response':response})
    result=dict(scope_sha256=a,status='REVIEW_REQUIRED',business_acceptance_verified=False,synthetic_acceptance=passed,provider_invoked=True,response_sha256=sha(job/'response.json'),record_sha256=sha(job/'record.json'))
    put(job/'project-result.json',result); store.finish(a,digest(result))
    with journal.db: journal.db.execute("update attempts set state='FINISHED',result=? where id=? and state='STARTED'",(json.dumps(result,sort_keys=True),a))
    return result
