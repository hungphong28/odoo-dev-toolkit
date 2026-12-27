"""Deterministic, read-only skill selection; no execution authority."""
import json
from knowledge_v050 import ROOT, discover


def select(tags, risk, root=ROOT):
    if risk not in {'low','medium','high','critical'}:
        raise ValueError('INVALID_RISK')
    if not isinstance(tags, list) or any(not isinstance(t,str) or not t.strip() for t in tags):
        raise ValueError('INVALID_TAGS')
    catalog = json.loads((root/'knowledge/skill-routing.json').read_text())
    names = [x['name'] for x in catalog]
    actual = {x['name'] for x in discover(root)}
    if len(names)!=30 or len(set(names))!=30 or set(names)!=actual:
        raise ValueError('SKILL_CATALOG_MISMATCH')
    tags = {t.strip().lower() for t in tags}
    required = {'max-task-classification','max-evidence-verification'}
    if risk in {'high','critical'}:
        required.update({'max-security-review','max-security-approval','max-automated-qa'})
    return {'skills':[x['name'] for x in catalog if x['name'] in required or tags.intersection(x['tags'])], 'execution_authorized':False, 'risk':risk}
