"""Explicit task seeds, verified source windows and bounded local pages."""
from context_optimizer import source_pack, encoded, verify_identity

def retrieve(root, database, queries, max_bytes=65536):
    if not isinstance(queries, (list, tuple)) or not 1 <= len(queries) <= 32:
        raise ValueError('Invalid task seeds')
    if any(not isinstance(q,str) or not q.strip() or len(q)>256 for q in queries):
        raise ValueError('Invalid seed')
    if not 1024 <= max_bytes <= 200000:
        raise ValueError('Invalid budget')
    verify_identity(root,database)
    queries=list(dict.fromkeys(q.strip() for q in queries))
    packs=[source_pack(root,database,q,max_bytes=200000) for q in queries]
    missing=[p['query'] for p in packs if not p['records']]
    limited=[p['query'] for p in packs if p['truncated']]
    pages=[]; seen=set(); omitted=0
    page={'records':[]}
    # Round-robin across seeds, so broad queries cannot monopolize page one.
    for i in range(max(len(p['records']) for p in packs)):
        for p in packs:
            if i>=len(p['records']): continue
            r=p['records'][i]
            key=(r['path'],r['sha256'],r['start_line'],r['end_line'])
            if key in seen: continue
            seen.add(key)
            if len(encoded({'records':[r]}))>max_bytes:
                omitted+=1; continue
            if len(encoded({'records':page['records']+[r]}))>max_bytes:
                pages.append(page); page={'records':[]}
            page['records'].append(r)
    if page['records']: pages.append(page)
    return {'pages':pages,'missing':missing,'limited':limited,'oversized_records':omitted,'source_verified':True,'semantic_completeness_verified':False,'external_transfer_authorized':False}
