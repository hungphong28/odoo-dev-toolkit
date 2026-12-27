"""Read-only task plan; version is explicit runtime evidence, not inferred."""
import re
from skill_router import select


def plan(tags, risk, runtime_version, size):
    if not isinstance(runtime_version,str) or not re.fullmatch(r'(?:1[4-9]|20)\.0(?:[-+][A-Za-z0-9.]+)?',runtime_version):
        raise ValueError('VERIFIED_RUNTIME_VERSION_REQUIRED')
    if size not in ('S','M','L','XL'):
        raise ValueError('INVALID_SIZE')
    tags = list(tags) if isinstance(tags,list) else tags
    result = select(tags,risk)
    result['skills'] = list(dict.fromkeys(result['skills']+select(['odoo','version','test'],risk)['skills']))
    if size in ('L','XL'):
        result['skills'] = list(dict.fromkeys(result['skills']+select(['spec','plan','review'],risk)['skills']))
    return dict(result, runtime_version=runtime_version, size=size, version_verified=False, runtime_evidence_required=True, gates=['SAFETY','SOURCE','QA','GIT_PR','DEV_DEPLOY','DEV_UAT','RELEASE_CONTROL','PROD_ACCEPTANCE','CLEANUP'])
