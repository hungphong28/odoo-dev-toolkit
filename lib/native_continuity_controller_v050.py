"""Read-only continuity decisions over the actual controller journal."""
from native_controller_v050 import plan, execute
from native_approval_v050 import fingerprint
from native_failover_v050 import next_step

def continuation(journal, store, task, provider, failure, states, *, checkpoint_verified=False, active_job=False):
    scope,_=plan(task,provider)
    rows=journal.status(task)
    if active_job: return dict(action='WAIT_ACTIVE_JOB',execution_authorized=False)
    if any(r['state']=='STARTED' for r in rows): return dict(action='RECONCILE_SIDE_EFFECTS',execution_authorized=False)
    for row in rows:
        expected,_=plan(task,row['provider'])
        if row['id']!=fingerprint(expected): return dict(action='STOP_SCOPE_DRIFT',execution_authorized=False)
        try: approval=store.status(row['id'])
        except ValueError: return dict(action='RECONCILE_SIDE_EFFECTS',execution_authorized=False)
        if approval['state']!='FINISHED': return dict(action='RECONCILE_SIDE_EFFECTS',execution_authorized=False)
        if row['result']=='PASSED': return dict(action='CONTINUE_NEXT_GATE',execution_authorized=False)
        if row['result']=='FAILED': return dict(action='DEBUG_CURRENT_TASK',execution_authorized=False)
        return dict(action='STOP_UNCLASSIFIED_ERROR',execution_authorized=False)
    return next_step(provider,failure,states,approval_state='NONE',checkpoint_verified=checkpoint_verified)


def project_continuation(root, scope, *, recovery=None, active_job=False,
                         authentication_verified=False, retry_approved=False):
    """Read-only project controller. Caller holds runtime lock; flags are advisory, not grants."""
    import json, sqlite3, hashlib
    from pathlib import Path
    from contextlib import closing
    from secure_context_bundle import digest
    from project_auth_continuity_v050 import authentication_decision
    def decision(action):
        return dict(action=action, execution_authorized=False, automatic_retry=False)
    if active_job: return decision('WAIT_ACTIVE_JOB')
    def read(p): return json.loads(p.read_text())
    def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
    def rows(base, name, sql, args):
        with closing(sqlite3.connect((base/name).resolve().as_uri()+'?mode=ro', uri=True)) as db:
            return db.execute(sql,args).fetchall()
    try:
        if scope['mode']!='PROJECT_SYNTHETIC_LIVE': return decision('STOP_SCOPE_DRIFT')
        a=fingerprint(scope); provider=scope['provider']; root=Path(root)
        def inspect(base):
            job=base/provider
            if read(job/'scope.json')!=scope or read(job/'model-release.json')!=dict(scope=scope,approval=a):
                raise ValueError('scope drift')
            approval=rows(base,'approval.sqlite','select state,evidence from approvals where id=? and scope=? and task=?',(a,a,scope['task']))
            journal=rows(base,'journal.sqlite','select state,result from attempts where id=? and task=? and provider=?',(a,scope['task'],provider))
            if len(approval)!=1 or len(journal)!=1: raise ValueError('missing state')
            return job,approval[0],journal[0]
        def passed(job,approval,journal):
            result=read(job/'project-result.json'); record=read(job/'record.json')
            return (approval==('FINISHED',digest(result)) and journal[0]=='FINISHED' and json.loads(journal[1])==result
                and result['scope_sha256']==a and result['synthetic_acceptance'] is True
                and result['business_acceptance_verified'] is False
                and result['record_sha256']==sha(job/'record.json') and result['response_sha256']==sha(job/'response.json')
                and record['provider']==provider and record['execution_kind']=='LIVE' and record['status']=='SUCCEEDED'
                and record['workspace_write'] is False and record['api_key_mode'] is False
                and read(job/'response.json')['response'].strip()=='MAX_PROJECT_RESULT 42')
        job,approval,journal=inspect(root)
        if approval[0]=='FINISHED' and journal[0]=='FINISHED':
            return decision('CONTINUE_NEXT_GATE' if passed(job,approval,journal) else 'RECONCILE_SIDE_EFFECTS')
        if approval!=('RUNNING',None) or journal!=('STARTED',None): return decision('RECONCILE_SIDE_EFFECTS')
        result=read(job/'execution.json'); final=read(job/'final-state.json')
        d=authentication_decision(result,final,release_verified=True,authentication_verified=authentication_verified,retry_approved=retry_approved)
        if recovery is not None:
            if d['action']=='RECONCILE_SIDE_EFFECTS': return d
            rec=Path(recovery); link=read(rec/'recovery.json')
            if (link['previous']!=str(root) or link['old_journal_preserved'] is not True or link['claude']!='AUTH_401_RETRY_APPROVED_ONCE'
                or link['old_error_sha256']!=sha(job/'execution.json') or link['old_release_sha256']!=sha(job/'model-release.json') or provider!='claude'):
                return decision('RECONCILE_SIDE_EFFECTS')
            return decision('CONTINUE_NEXT_GATE' if passed(*inspect(rec)) else 'RECONCILE_SIDE_EFFECTS')
        return d
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):
        return decision('RECONCILE_SIDE_EFFECTS')
