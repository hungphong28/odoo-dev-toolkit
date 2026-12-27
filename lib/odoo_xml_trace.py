"""Read-only XML ID and view inheritance evidence from the static index."""
import json
import re
from source_graph import readonly


def trace_xml(database, xml_id):
    if not isinstance(xml_id, str) or not re.fullmatch(r'[\w]+\.[\w.]+', xml_id):
        raise ValueError('QUALIFIED_XML_ID_REQUIRED')
    db = readonly(database)
    try:
        definitions, children, references = [], [], []
        for row in db.execute('''SELECT files.path, files.addon, files.sha256,
            symbols.kind, symbols.name, symbols.metadata FROM symbols JOIN files USING(path)
            WHERE symbols.kind IN ('xml_id','view','xml_reference') ORDER BY files.path, symbols.name'''):
            record = dict(row)
            meta = json.loads(record['metadata']); record['metadata'] = meta
            def qualify(ref):
                return ref if '.' in ref else record['addon'] + '.' + ref
            if record['kind'] in ('xml_id','view') and record['name'] == xml_id:
                definitions.append(record)
            if record['kind'] == 'view':
                ref = meta.get('inherit_id', {}).get('ref')
                if ref and qualify(ref) == xml_id:
                    children.append(record)
            if record['kind'] == 'xml_reference' and qualify(record['name']) == xml_id:
                references.append(record)
        return {'xml_id':xml_id,'status':'FOUND_STATIC' if definitions else 'UNCERTAIN',
                'definitions':definitions,'direct_inheriting_views':children,'references':references,
                'runtime_verified':False}
    finally:
        db.close()
