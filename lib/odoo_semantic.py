"""Exact model/field lookup over the existing static source graph."""
import json
from source_graph import readonly


def trace(database, model, field=None):
    if not isinstance(model, str) or not model.strip():
        raise ValueError('MODEL_REQUIRED')
    db = readonly(database)
    try:
        records = []
        for row in db.execute('''SELECT files.path, files.addon, files.sha256,
            symbols.kind, symbols.name, symbols.line, symbols.metadata
            FROM symbols JOIN files USING(path)
            WHERE symbols.kind IN ('model','field','method')
            ORDER BY files.path, symbols.line'''):
            record = dict(row)
            meta = json.loads(record['metadata'])
            owner = meta.get('model')
            inherit = meta.get('inherit')
            matches = (record['name'] == model or inherit == model or
                       isinstance(inherit, list) and model in inherit) if record['kind'] == 'model' else (owner == model or isinstance(owner, list) and model in owner)
            if not matches:
                continue
            if field is not None and record['kind'] != 'model' and (record['kind'] != 'field' or record['name'] != field):
                continue
            record['metadata'] = meta
            records.append(record)
        found = any(r['kind'] == ('field' if field is not None else 'model') for r in records)
        return {'model':model,'field':field,'status':'FOUND_STATIC' if found else 'UNCERTAIN', 'runtime_verified':False,'records':records}
    finally:
        db.close()
