"""Read-only source version evidence; never imports or executes Odoo code."""
import ast
import hashlib
from pathlib import Path
from source_graph import safe_read
from odoo_task_plan import plan


def inspect_release(root):
    root = Path(root).resolve(strict=True)
    path = root / 'odoo' / 'release.py'
    if path.resolve(strict=True) != path:
        raise ValueError('SYMLINK_RELEASE_PATH')
    raw = safe_read(path)
    tree = ast.parse(raw)
    matches = [n.value for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'version_info' for t in n.targets)]
    if len(matches) != 1 or not isinstance(matches[0], ast.Tuple):
        raise ValueError('UNKNOWN_RELEASE_FORMAT')
    parts = matches[0].elts
    if len(parts) < 2 or any(not isinstance(p, ast.Constant) or type(p.value) is not int for p in parts[:2]):
        raise ValueError('UNKNOWN_RELEASE_VERSION')
    version = '.'.join(str(p.value) for p in parts[:2])
    return {'version': version, 'source_sha256': hashlib.sha256(raw).hexdigest(), 'source_path': str(path), 'runtime_verified': False}


def plan_from_source(root, tags, risk, size):
    evidence = inspect_release(root)
    return dict(plan(tags, risk, evidence['version'], size), source_version_evidence=evidence, source_version_verified=True)
