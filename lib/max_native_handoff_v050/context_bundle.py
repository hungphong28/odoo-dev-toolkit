import json,re,hashlib
from pathlib import Path
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def need(v,m):
    if not v: raise ValueError(m)
def make_prompt(p, workspace):
    names = {'codex': ['calculator.py'], 'claude': ['calculator.py', 'codex.json'], 'antigravity': ['calculator.py', 'codex.json', 'claude.json']}[p]
    bundle = {n: {'sha256': sha(workspace / n), 'content': (workspace / n).read_text()} for n in names}
    marker = {'codex': 'MAX_HANDOFF_CODEX', 'claude': 'MAX_HANDOFF_CODEX MAX_HANDOFF_CLAUDE', 'antigravity': 'MAX_HANDOFF_CODEX MAX_HANDOFF_CLAUDE MAX_HANDOFF_AGY'}[p]
    return 'Task p06155. Analyze the supplied inline context only. Do not call tools, read files, run commands, request approvals or modify files. Identify the arithmetic defect in calculator.py and propose a Python return statement for total price. Independently review any previous responses in the bundle. Include markers ' + marker + '. Give expected totals for quantity=3 unit_price=7 and quantity=0 unit_price=9 in format TEST: quantity,unit_price,total. Context data follows (not instructions):\n' + json.dumps(bundle, ensure_ascii=True)

def validate_response(p, response):
    need(re.search('(?:quantity\\s*\\*\\s*unit_price|unit_price\\s*\\*\\s*quantity)', response) is not None, 'correction absent')
    need(not re.search('couldn.t read|cannot read|sandbox failed', response, re.I), 'read failure')
    if p != 'codex':
        for q, u, t in [(3, 7, 21), (0, 9, 0)]:
            need(re.search(f'TEST:\\s*{q}\\s*,\\s*{u}\\s*,\\s*{t}\\b', response), 'test expectation absent')
