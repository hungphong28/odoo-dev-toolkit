"""Bounded orchestration replay. No live authority or native invocation."""
from native_failover_v050 import next_step

def orchestrate(provider, states, observe, checkpoint, *, limit=3):
    if type(limit) is not int or not 1 <= limit <= 3: raise ValueError('limit')
    attempted=[]
    for _ in range(limit):
        if provider in attempted: raise ValueError('duplicate provider')
        attempted.append(provider)
        event=observe(provider)
        if event.get('mode')!='SIMULATED': raise ValueError('simulation only')
        verified=checkpoint(provider,event) is True
        plan=next_step(provider,event['failure'],states,approval_state=event['approval_state'],checkpoint_verified=verified,active_job=event.get('active_job',False),released=event.get('released',False),attempted=tuple(attempted))
        if plan['action']!='FAILOVER_PROVIDER' or not verified:
            return dict(plan,attempted=attempted,live_execution=False)
        provider=plan.get('provider')
        if provider not in states or provider in attempted: raise ValueError('invalid route')
    return dict(action='WAIT_PROVIDER_AVAILABLE',attempted=attempted,execution_authorized=False,live_execution=False)
