"""Local-only dirty worktree evidence; no execution or export authority."""
import base64
import hashlib
import os
from pathlib import Path
import subprocess
import stat
import tempfile
from task_continuity import canonical, workspace_writer_lock, hash_value
from secure_context_bundle import inspect_record, normalize_scope

LIMIT = 16 * 1024 * 1024

def git(root, *args):
    return subprocess.check_output(['git','-C',str(root),*args], timeout=60,
        env=dict(os.environ,GIT_OPTIONAL_LOCKS='0',GIT_TERMINAL_PROMPT='0'), stderr=subprocess.PIPE)

def inspect_bytes(name, data, scope, binary_paths):
    sha = hashlib.sha256(data).hexdigest()
    try:
        text = data.decode('utf-8')
        if '\x00' in text: raise UnicodeError('binary')
    except UnicodeError:
        if name not in binary_paths: raise ValueError('BINARY_APPROVAL_REQUIRED')
        # Local-only opaque bytes; scan common encodings, never authorize export.
        text = data.decode('latin-1')
        for encoding in ('utf-16-le', 'utf-16-be'):
            candidate = data.decode(encoding, errors='ignore')
            inspect_record(dict(path=name,sha256=sha,source=candidate,start_line=1,end_line=max(1,len(candidate.splitlines()))),scope)
    inspect_record(dict(path=name,sha256=sha,source=text,start_line=1,end_line=max(1,len(text.splitlines()))),scope)


def capture(root, scope, binary_paths=()):
    root = Path(root).resolve()
    if Path(os.fsdecode(git(root,'rev-parse','--show-toplevel').rstrip(b'\n'))).resolve()!=root:
        raise ValueError('GIT_ROOT_MISMATCH')
    scope = normalize_scope(scope)
    from secure_context_bundle import validate_path, in_scope
    binary_paths = sorted(set(binary_paths))
    if any(not in_scope(validate_path(name).as_posix(),scope) for name in binary_paths):
        raise ValueError('BINARY_SCOPE_MISMATCH')
    head = git(root,'rev-parse','HEAD').decode().strip()
    status = git(root,'status','--porcelain=v1','-z','--untracked-files=all','--no-renames')
    rows=[]; total=0
    for entry in status.split(b'\0'):
        if not entry: continue
        code=entry[:2].decode('ascii'); name=entry[3:].decode('utf-8'); p=root/name
        if code not in {' M','M ','MM',' A','A ','AM',' D','D ','MD','AD','??'}:
            raise ValueError('UNSUPPORTED_WORKTREE_STATUS')
        if any(q.is_symlink() for q in [p,*p.parents] if q!=root and root in q.parents):
            raise ValueError('SYMLINK_REJECTED')
        if p.exists() and (not p.is_file() or p.stat().st_nlink != 1 or p.stat().st_size > LIMIT): raise ValueError('UNSAFE_WORKTREE_FILE')
        data=p.read_bytes() if p.exists() else b''
        total+=len(data)
        if total>LIMIT: raise ValueError('WORKTREE_BUDGET')
        sha=hashlib.sha256(data).hexdigest()
        inspect_bytes(name,data,scope,binary_paths)
        if code[0] in ('M','A'):
            staged=git(root,'show',':'+name)
            total+=len(staged)
            if total>LIMIT: raise ValueError('WORKTREE_BUDGET')
            inspect_bytes(name,staged,scope,binary_paths)
        rows.append(dict(path=name,status=code,exists=p.exists(),sha256=sha,content=base64.b64encode(data).decode('ascii'), executable=bool(p.stat().st_mode & stat.S_IXUSR) if p.exists() else False))
    # Preserve staged content separately, including partial staging.
    patch=git(root,'diff','--cached','--binary','--no-ext-diff','--no-textconv','HEAD')
    total+=len(patch)
    if total>LIMIT: raise ValueError('WORKTREE_BUDGET')
    from secure_context_bundle import PATTERNS
    if any(p.search(patch.decode('utf-8')) for p in PATTERNS.values()): raise ValueError('SENSITIVE_STAGED_CONTEXT')
    return dict(head=head,files=rows,staged_patch=base64.b64encode(patch).decode('ascii'), **({'binary_paths':binary_paths} if binary_paths else {}))

def checkpoint_worktree(store, root, scope, revision, handoff=None, binary_paths=(), context=None):
    if context is not None:
        from shared_handoff import validate_context
        context=validate_context(context)
    with workspace_writer_lock(store.root):
        state=store.read()
        store._expect_revision(state,revision)
        if store._unresolved(state): raise RuntimeError('JOB_RECONCILIATION_REQUIRED')
        if hash_value(normalize_scope(scope)) != state['scope']: raise ValueError('SCOPE_MISMATCH')
        first=capture(root,scope,binary_paths)
        if hash_value(first['head']) != state['baseline']: raise ValueError('BASELINE_MISMATCH')
        if first!=capture(root,scope,binary_paths): raise RuntimeError('WORKTREE_DRIFT')
        payload=canonical(dict(project=state['project'],task=state['task'],baseline=state['baseline'],scope=state['scope'],revision=revision,worktree=first, **({'context':context} if context is not None else {})))
        fd,name=tempfile.mkstemp(prefix='worktree-',suffix='.json',dir=store.root)
        try:
            with os.fdopen(fd,'wb') as f: f.write(payload); f.flush(); os.fsync(f.fileno())
            dirfd=os.open(store.root,os.O_DIRECTORY)
            try: os.fsync(dirfd)
            finally: os.close(dirfd)
            if handoff is not None:
                return store.handoff(*handoff, expected_revision=revision, source_evidence=name)
            return store.checkpoint('source',name,revision)
        except BaseException:
            raise

def restore_worktree(store, repository, destination, scope, revision):
    """Restore only into a new detached worktree; never authorize execution."""
    import json
    from task_continuity import evidence_hash
    from secure_context_bundle import validate_path
    scope=normalize_scope(scope)
    destination=Path(destination).absolute()
    repository=Path(repository).resolve()
    with workspace_writer_lock(store.root):
        state=store.read(); store._expect_revision(state,revision)
        if store._unresolved(state): raise RuntimeError('JOB_RECONCILIATION_REQUIRED')
        if hash_value(scope)!=state['scope']: raise ValueError('SCOPE_MISMATCH')
        item=next((x for x in reversed(state.get('checkpoints',[])) if x['kind']=='source'),None)
        if not item or evidence_hash(item['evidence'])!=item['sha256']: raise ValueError('CHECKPOINT_INTEGRITY_REQUIRED')
        payload=json.loads(Path(item['evidence']).read_bytes())
        if any(payload[k]!=state[k] for k in ('project','task','baseline','scope')): raise ValueError('CHECKPOINT_BINDING_MISMATCH')
        snapshot=payload['worktree']; head=snapshot['head']
        if hash_value(head)!=state['baseline'] or payload['revision']>=revision: raise ValueError('CHECKPOINT_BINDING_MISMATCH')
        if destination.exists() or destination.is_symlink() or repository in destination.parents: raise ValueError('DESTINATION_NOT_NEW')
        git(repository,'-c','core.hooksPath=/dev/null','worktree','add','--detach',str(destination),head)
        try:
            patch=base64.b64decode(snapshot['staged_patch'],validate=True)
            if patch:
                subprocess.run(['git','-C',str(destination),'apply','--index','-'],input=patch,check=True,timeout=60,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            for row in snapshot['files']:
                name=validate_path(row['path']); p=destination/name
                if any(q.is_symlink() for q in [p,*p.parents] if q!=destination and destination in q.parents): raise ValueError('SYMLINK_REJECTED')
                data=base64.b64decode(row['content'],validate=True)
                if hashlib.sha256(data).hexdigest()!=row['sha256']: raise ValueError('SOURCE_HASH_MISMATCH')
                inspect_bytes(row['path'],data,scope,snapshot.get('binary_paths',[]))
                if row['exists']:
                    p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data)
                    p.chmod(0o755 if row['executable'] else 0o644)
                elif p.exists(): p.unlink()
            if capture(destination,scope,snapshot.get('binary_paths',[]))!=snapshot: raise RuntimeError('RESTORE_MISMATCH')
            store._expect_revision(store.read(),revision)
            return dict(destination=str(destination),revision=revision,source_verified=True,execution_authorized=False,external_transfer_authorized=False,shared_context=payload.get('context'))
        except BaseException:
            git(repository,'worktree','remove','--force',str(destination)); raise


def reconcile_source_evidence(store, revision):
    """Inventory interrupted writes without deleting or adopting evidence."""
    from task_continuity import evidence_hash
    with workspace_writer_lock(store.root):
        with store.lock():
            state=store._load(); store._expect_revision(state,revision)
            referenced={Path(x['evidence']).absolute():x for x in state.get('checkpoints',[]) if x['kind']=='source'}
            invalid=[]
            for path,item in referenced.items():
                try:
                    if evidence_hash(path)!=item['sha256']: invalid.append(str(path))
                except (OSError,ValueError): invalid.append(str(path))
            orphaned=[str(p) for p in sorted(store.root.glob('worktree-*.json')) if p.absolute() not in referenced]
            return dict(revision=revision, invalid=invalid, orphaned=orphaned, execution_authorized=False)
