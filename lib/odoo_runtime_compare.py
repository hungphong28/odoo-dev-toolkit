"""Compare source version with an explicitly supplied runtime observation.
An observation is not authenticated runtime evidence; never upgrades trust.
"""
import re
from odoo_runtime_evidence import inspect_release


def compare(root, observed):
    if not isinstance(observed, str):
        raise ValueError('INVALID_RUNTIME_OBSERVATION')
    match = re.fullmatch(r'(?:Odoo Server )?(\d+\.\d+)(?:[-+.]\w[\w.+-]*)?', observed.strip())
    if not match:
        raise ValueError('INVALID_RUNTIME_OBSERVATION')
    source = inspect_release(root)
    return dict(source, observed_version=match[1],
                comparison='MATCH_UNVERIFIED' if match[1] == source['version'] else 'MISMATCH',
                runtime_verified=False)
