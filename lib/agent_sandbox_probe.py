"""Offline sandbox capability probe; never launches an AI provider."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def probe():
    if os.geteuid() == 0:
        return {'status': 'BLOCKED', 'reason': 'ROOT_RUNTIME', 'execution_authorized': False}
    tool = shutil.which('bwrap', path='/usr/bin:/bin')
    if not tool:
        return {'status': 'BLOCKED', 'reason': 'SANDBOX_TOOL_NOT_FOUND', 'execution_authorized': False}
    with tempfile.TemporaryDirectory() as tmp:
        marker = Path(tmp) / 'host-marker'
        marker.write_text('private')
        cmd = [tool, '--unshare-all', '--die-with-parent', '--new-session', '--clearenv',
               '--ro-bind', '/usr', '/usr', '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp']
        for path in ('/bin', '/lib', '/lib64'):
            if os.path.islink(path):
                cmd += ['--symlink', os.readlink(path), path]
            elif os.path.isdir(path):
                cmd += ['--ro-bind', path, path]
        cmd += ['--', '/bin/sh', '-c', 'test ! -e "$1" && test ! -e /run/docker.sock && test ! -e /var/run/docker.sock && test ! -e /opt && test ! -e /root && test ! -e /home', 'probe', str(marker)]
        try:
            result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=15, env={'PATH':'/usr/bin:/bin'}, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return {'status':'BLOCKED','reason':'PROBE_FAILED','execution_authorized':False}
        return {'status':'PROBE_PASS' if result.returncode == 0 else 'BLOCKED',
                'reason':'OFFLINE_FILESYSTEM_PROBE_ONLY' if result.returncode == 0 else 'PROBE_FAILED',
                'execution_authorized':False}
