"""Explicit local metadata package; no source export or execution authority."""
import hashlib
import os
import tempfile
import zipfile
from pathlib import Path
from agent_recovery import recovery_manifest
from task_continuity import canonical


def create(store, revision, destination):
    destination = Path(destination)
    if destination.suffix != '.zip':
        raise ValueError('ZIP_REQUIRED')
    manifest = recovery_manifest(store, revision)
    data = canonical(manifest)
    digest = hashlib.sha256(data).hexdigest()
    fd, name = tempfile.mkstemp(dir=destination.parent, prefix='.recovery-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.writestr('recovery.json', data)
                archive.writestr('SHA256SUMS', digest+'  recovery.json\n')
            stream.flush()
            os.fsync(stream.fileno())
        if recovery_manifest(store, revision) != manifest:
            raise ValueError('RECOVERY_DRIFT')
        os.link(name, destination)  # exclusive publication; never overwrite
        return {'sha256': hashlib.sha256(destination.read_bytes()).hexdigest(),
                'source_included': False, 'external_transfer_authorized': False}
    finally:
        os.unlink(name)
