"""Offline, private, scope-bound FTS5 index of explicitly selected command logs.

No command execution, network, automatic transfer, or reading outside the store.
Raw logs are operator-owned and unchanged. Stored text is heuristically redacted;
do not ingest secrets, dumps, or customer data.
"""
import hashlib
import json
import os
import re
import sqlite3
import stat
from pathlib import Path
from contextlib import contextmanager
from context_optimizer import encoded, read_regular
from output_guard import clean_lines, ERROR, WARNING

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")
KINDS = ("git","docker","odoo","postgres","python","browser","generic")
MAX_LOG = 8*1024*1024
MAX_DB = 64*1024*1024
MAX_ROWS = 25000

def private_directory(path):
    p = Path(path).absolute()
    if p.resolve(strict=True) != p:
        raise ValueError("UNSAFE_STORE_PATH")
    st = p.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError("PRIVATE_STORE_REQUIRED")
    # Reject untrusted writable ancestors (sticky /tmp is permitted).
    for parent in p.parents:
        st = parent.stat()
        if st.st_uid not in (0,os.getuid()) or (st.st_mode & 0o022 and not st.st_mode & stat.S_ISVTX):
            raise ValueError("UNSAFE_STORE_ANCESTOR")
    return p

def scope(project, task, commit):
    if not all(isinstance(x,str) and ID.fullmatch(x) for x in (project,task)) or not isinstance(commit,str) or not COMMIT.fullmatch(commit):
        raise ValueError("INVALID_SCOPE")
    return json.dumps([project,task,commit],separators=(",",":"))

@contextmanager
def connect(store, binding, create=False):
    root = private_directory(store)
    db = root/"output.sqlite"
    if not db.exists() and not db.is_symlink():
        if not create: raise ValueError("INDEX_NOT_INITIALIZED")
        fd=os.open(db,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600); os.close(fd)
    st=db.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1 or st.st_mode&0o077 or st.st_size>MAX_DB:
        raise ValueError("UNSAFE_EVIDENCE_INDEX")
    for suffix in ("-wal","-shm","-journal"):
        side=Path(str(db)+suffix)
        if side.exists() or side.is_symlink():
            si=side.lstat()
            if not stat.S_ISREG(si.st_mode) or si.st_nlink!=1 or si.st_uid!=os.getuid() or si.st_mode&0o077:
                raise ValueError("UNSAFE_INDEX_SIDECAR")
    c=sqlite3.connect(str(db),timeout=3)
    try:
        c.execute("PRAGMA trusted_schema=OFF")
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA secure_delete=ON")
        c.execute("PRAGMA max_page_count="+str(MAX_DB//c.execute("PRAGMA page_size").fetchone()[0]))
        with c:
            c.execute("CREATE TABLE IF NOT EXISTS scope(binding TEXT PRIMARY KEY)")
            existing=c.execute("SELECT binding FROM scope").fetchall()
            if not existing and create: c.execute("INSERT INTO scope VALUES (?)",(binding,))
            elif existing!=[(binding,)]: raise ValueError("EVIDENCE_SCOPE_MISMATCH")
            c.execute("CREATE TABLE IF NOT EXISTS logs(name TEXT PRIMARY KEY, digest TEXT NOT NULL, exit_code INTEGER NOT NULL, kind TEXT NOT NULL, bytes INTEGER NOT NULL, lines INTEGER NOT NULL)")
            c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS evidence USING fts5(name UNINDEXED, line UNINDEXED, text, tokenize='unicode61')")
        yield root,c
    finally: c.close()

def record(store,project,task,commit,name,exit_code,kind="generic",max_bytes=2048):
    b=scope(project,task,commit)
    if not isinstance(name,str) or not ID.fullmatch(name) or not name.endswith(".log") or kind not in KINDS or type(exit_code) is not int or not 0<=exit_code<=255 or not 1024<=max_bytes<=16000:
        raise ValueError("INVALID_OUTPUT_RECORD")
    root=private_directory(store)
    logs=private_directory(root/"logs")
    path=logs/name
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
        raise ValueError("UNSAFE_RAW_LOG")
    raw=read_regular(path,MAX_LOG)
    digest=hashlib.sha256(raw).hexdigest()
    lines=list(clean_lines(raw.decode("utf-8","replace")))
    if len(lines)>MAX_ROWS: raise ValueError("LOG_LINE_LIMIT")
    with connect(root,b,True) as (_,c):
        with c:
            c.execute("BEGIN IMMEDIATE")
            old=c.execute("SELECT digest,exit_code,kind FROM logs WHERE name=?",(name,)).fetchone()
            if old and old!=(digest,exit_code,kind): raise ValueError("EVIDENCE_NAME_DRIFT")
            if not old:
                total=c.execute("SELECT coalesce(sum(lines),0) FROM logs").fetchone()[0]
                if total+len(lines)>MAX_ROWS: raise ValueError("EVIDENCE_ROW_LIMIT")
                c.execute("INSERT INTO logs VALUES (?,?,?,?,?,?)",(name,digest,exit_code,kind,len(raw),len(lines)))
                c.executemany("INSERT INTO evidence(name,line,text) VALUES (?,?,?)",((name,i+1,line) for i,line in enumerate(lines)))
    result=dict(status="PASS" if exit_code==0 else "FAIL",exit_code=exit_code,kind=kind,log=name,raw_sha256=digest,raw_bytes=len(raw),raw_lines=len(lines),evidence_indexed=True,execution_authorized=False,external_transfer_authorized=False)
    # Extract counts, never command arguments, customer paths, or row contents.
    result["counts"]={"errors":sum(bool(ERROR.search(x)) for x in lines),
                      "warnings":sum(bool(WARNING.search(x)) for x in lines)}
    if kind=="python":
        counts=[int(m.group(1)) for x in lines if (m:=re.match(r"^Ran (\d{1,8}) tests? in ",x))]
        if counts: result["counts"]["reported_tests"]=sum(counts)
    elif kind=="git":
        result["counts"]["porcelain_rows"]=sum(bool(re.match(r"^(?:[ MADRCU?!]{2}) ",x)) for x in lines)
    elif kind=="postgres":
        counts=[int(m.group(1)) for x in lines if (m:=re.fullmatch(r"\((\d{1,8}) rows?\)",x.strip()))]
        if counts: result["counts"]["reported_rows"]=sum(counts)
    # PASS always metadata only. Failure shares redacted limited diagnostics.
    if exit_code:
        result["diagnostics"]=[]
        for i in reversed(range(len(lines))):
            if not ERROR.search(lines[i]) and not WARNING.search(lines[i]): continue
            result["diagnostics"].append({"line":i+1,"text":lines[i][:350]})
            if len(encoded(result))>max_bytes-64:
                result["diagnostics"].pop();break
            if len(result["diagnostics"])>=6:break
    result["visible_bytes"]=0
    for _ in range(3): result["visible_bytes"]=len(encoded(result))
    if len(encoded(result))>max_bytes: raise ValueError("OUTPUT_BUDGET_EXCEEDED")
    return result

def search(store,project,task,commit,query,max_bytes=4096,limit=12):
    b=scope(project,task,commit)
    if not isinstance(query,str) or len(query)>240 or not 1<=limit<=50 or not 1024<=max_bytes<=16000:
        raise ValueError("INVALID_EVIDENCE_QUERY")
    terms=re.findall(r"\w+",query,flags=re.UNICODE)
    if not terms or len(terms)>12: raise ValueError("INVALID_EVIDENCE_QUERY")
    q=" AND ".join('"'+x+'"' for x in terms)
    result=dict(records=[],truncated=False,execution_authorized=False,external_transfer_authorized=False)
    with connect(store,b) as (_,c):
        rows=c.execute("SELECT name,line,text FROM evidence WHERE evidence MATCH ? ORDER BY bm25(evidence),rowid LIMIT ?",(q,limit+1))
        for name,line,text in rows:
            if len(result["records"])>=limit:
                result["truncated"]=True;break
            result["records"].append(dict(log=name,line=line,text=text))
            if len(encoded(result))>max_bytes:
                result["records"].pop();result["truncated"]=True;break
    return result
