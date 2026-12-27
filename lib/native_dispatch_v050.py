"""Root-operated, explicitly approved synthetic inline native dispatch."""
import argparse, hashlib, json, os, pathlib, fcntl, sys, time
from native_approval_v050 import ApprovalStore, fingerprint
from native_execution_v050 import ExecutionLedger
import native_runner_v050 as runner
P=pathlib.Path

def digest(b): return hashlib.sha256(b).hexdigest()
def scope_for(provider):
    prompt='Analyze inline data only. Do not use tools, read files, execute commands or modify files. Given quantity=3 and unit_price=7, return exactly MAX_DISPATCH_OK 21.'
    scope=dict(task='p06156g-synthetic',provider=provider,bundle_sha256=digest(prompt.encode()),runner_sha256=digest(P(runner.__file__).read_bytes()),mode='INLINE_READ_ONLY')
    return scope,prompt

def dispatch(store, ledger, scope, prompt, approval, job, invoke):
    if scope.get('mode') != 'INLINE_READ_ONLY': raise ValueError('legacy scope only')
    if approval != fingerprint(scope): raise ValueError('explicit scope approval mismatch')
    if digest(prompt.encode()) != scope['bundle_sha256']: raise ValueError('prompt drift')
    store.reserve(approval,scope)
    released=False
    def release():
        nonlocal released
        store.start(approval,scope)
        runner.put(job/'model-release.json',dict(scope=scope,approval=approval))
        released=True
    record,response=invoke(release)
    if not released: raise RuntimeError('missing release')
    if record['provider'] != scope['provider']: raise ValueError('provider mismatch')
    record['business_status']='PASSED' if response.strip()=='MAX_DISPATCH_OK 21' else 'FAILED'
    ledger.ingest(record)
    runner.put(job/'record.json',record)
    runner.put(job/'response.json',{'response':response})
    manifest=job/'dispatch.sha256'
    manifest.write_text(''.join(digest(x.read_bytes())+'  '+x.name+'\n' for x in sorted(job.iterdir()) if x.is_file() and not x.is_symlink() and x!=manifest))
    store.finish(approval,digest(manifest.read_bytes()))
    return record['business_status']

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('provider',choices=['codex','claude','antigravity']); parser.add_argument('--approve'); args=parser.parse_args()
    scope,prompt=scope_for(args.provider)
    if args.approve is None:
        print(json.dumps(dict(scope=scope,approval_fingerprint=fingerprint(scope),execution_authorized=False))); return
    raise SystemExit('Live CLI disabled: scope fingerprint is not PM authorization')
if __name__=='__main__': main()
