"""Bounded provider chain; no inference of quota from exception text."""
from native_approval_v050 import fingerprint
from native_controller_v050 import plan
import hashlib

class PreflightUnavailable(Exception):
    """Trusted adapter signal, only after verified cleanup and before release."""

def run_chain(journal, authority, store, ledger, task, grants, root, invoke):
    from native_dispatch_v050 import dispatch
    if journal.status(task): raise RuntimeError('existing history: reconcile first')
    if not grants or len(grants)>3 or len({p for p,k in grants})!=len(grants): raise ValueError('provider chain')
    scopes=[(plan(task,p),k) for p,k in grants]
    for (scope,prompt),key in scopes:
        a=fingerprint(scope); authority.claim(key,scope)
        job=root/('job-'+a); job.mkdir(mode=0o700)
        with journal.db:
            journal.db.execute('insert into attempts values (?,?,?,?,null)',(a,task,scope['provider'],'STARTED'))
        released=False
        def guarded(release):
            def gate():
                nonlocal released
                released=True
                release()
            return invoke(scope,prompt,job,gate)
        try:
            result=dispatch(store,ledger,scope,prompt,a,job,guarded)
        except PreflightUnavailable:
            # The trusted adapter must have returned a positive cleanup proof.
            # Never classify generic runner errors as this signal.
            if released or (job/'model-release.json').exists() or store.status(a)['state']!='RESERVED': raise RuntimeError('uncertain release')
            proof=job/'preflight-unavailable.json'
            if not proof.is_file() or proof.is_symlink(): raise RuntimeError('missing proof')
            import json
            data=json.loads(proof.read_text())
            if data.get('reason') not in ('PROVIDER_UNAVAILABLE','CONFIRMED_QUOTA') or data!={'scope':a,'cleanup_verified':True,'model_released':False,'reason':data.get('reason')}: raise RuntimeError('invalid proof')
            with store.db:
                c=store.db.execute("update approvals set state='ABORTED_PRE_RELEASE', evidence=? where id=? and state='RESERVED'",(hashlib.sha256(proof.read_bytes()).hexdigest(),a))
                if c.rowcount!=1: raise RuntimeError('reservation drift')
            with journal.db:
                c=journal.db.execute("update attempts set state='FINISHED',result=? where id=? and state='STARTED'",('PRE_RELEASE_QUOTA' if data['reason']=='CONFIRMED_QUOTA' else 'PRE_RELEASE_UNAVAILABLE',a))
                if c.rowcount!=1: raise RuntimeError('journal drift')
            continue
        with journal.db:
            c=journal.db.execute("update attempts set state='FINISHED',result=? where id=? and state='STARTED'",(result,a))
            if c.rowcount!=1: raise RuntimeError('journal drift')
        return result
    return 'WAIT_PROVIDER_AVAILABLE'
