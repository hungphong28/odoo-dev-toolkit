"""Evidence-only memory references and Linux process identity; no execution authority."""
import os
from pathlib import Path
from task_continuity import evidence_hash
LAYERS=('organization','engineering','project','task','execution','session')
def identity(pid):
    if type(pid) is not int or pid<=0: raise ValueError('INVALID_PID')
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    raw=Path(f'/proc/{pid}/stat').read_text()
    fields=raw.rsplit(')',1)[1].split()
    return dict(pid=pid,boot=boot,start_ticks=int(fields[19]))
def process_status(saved):
    try: current=identity(saved['pid'])
    except (OSError,ValueError,KeyError,IndexError): return 'UNKNOWN'
    return 'IDENTITY_MATCH' if current==saved else 'IDENTITY_CHANGED'
def registry(entries):
    if set(entries)!=set(LAYERS): raise ValueError('SIX_LAYERS_REQUIRED')
    return {layer:[dict(path=str(Path(p).absolute()),sha256=evidence_hash(p)) for p in entries[layer]] for layer in LAYERS}
def verify(entries):
    if set(entries)!=set(LAYERS): return False
    try: return all(evidence_hash(x['path'])==x['sha256'] for layer in LAYERS for x in entries[layer])
    except (OSError,ValueError,KeyError,TypeError): return False
