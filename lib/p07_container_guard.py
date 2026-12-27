"""Read-only container observation. Absence never proves completion."""
import json,re,subprocess
from pathlib import Path

def observe(job, invoke=subprocess.run):
    try:
        p=Path(job)/'container-id.txt'
        if p.is_symlink() or not p.is_file(): return 'UNKNOWN'
        cid=p.read_text().strip()
        if not re.fullmatch('[0-9a-f]{64}',cid): return 'UNKNOWN'
        r=invoke(['docker','inspect','--type','container',cid],capture_output=True,text=True,timeout=10,check=True)
        rows=json.loads(r.stdout)
        if len(rows)!=1 or rows[0]['Id']!=cid: return 'UNKNOWN'
        s=rows[0]['State']
        if any(s.get(k) is True for k in ('Running','Restarting','Paused')): return 'ACTIVE'
        if s.get('Running') is False and s.get('Status') in ('exited','dead'): return 'TERMINAL_OBSERVED'
    except (OSError,ValueError,TypeError,KeyError,IndexError,subprocess.SubprocessError): pass
    return 'UNKNOWN'
