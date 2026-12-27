"""Static transitive view inheritance; never claims registry validation."""
from odoo_xml_trace import trace_xml


def trace_chain(database, xml_id, limit=500):
    if type(limit) is not int or not 1 <= limit <= 5000:
        raise ValueError('INVALID_LIMIT')
    root = trace_xml(database, xml_id)
    pending = [xml_id]
    seen, edges, records = set(), set(), {}
    while pending and len(seen) < limit:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        result = root if node == xml_id else trace_xml(database, node)
        records[node] = result['definitions']
        for child in result['direct_inheriting_views']:
            name = child['name']
            edges.add((node, name))
            if name not in seen:
                pending.append(name)
    # Kahn traversal detects cycles without mistaking convergent edges for cycles.
    degree = dict.fromkeys(seen, 0)
    adjacency = {node: [] for node in seen}
    for parent, child in edges:
        if child in seen:
            degree[child] += 1
            adjacency[parent].append(child)
    ready = [n for n in degree if degree[n] == 0]
    count = 0
    while ready:
        node = ready.pop(); count += 1
        for child in adjacency[node]:
            degree[child] -= 1
            if degree[child] == 0:
                ready.append(child)
    return {'root': xml_id, 'status': root['status'], 'definitions': records,
            'edges': sorted(edges), 'truncated': bool(set(pending)-seen),
            'cycle_detected': count != len(seen), 'runtime_verified': False}
