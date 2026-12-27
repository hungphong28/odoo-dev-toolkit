import unittest,tempfile,pathlib,subprocess
from native_runner_v050 import quota_retry_patch
OLD='QUOTA_RC=0\n\ntimeout 75 /native/agy \\\n    --no-server \\\n    --settings /code/settings.json \\\n    usage --json \\\n    > /result/quota.private.json \\\n    2> /result/quota.private.stderr || QUOTA_RC=$?\n\necho "NATIVE_QUOTA_EXIT=$QUOTA_RC"\n\ntest "$QUOTA_RC" = 0\n'
class Test(unittest.TestCase):
 def scenario(self,first,second,expected,rc=0,marker=False):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d); (p/'result').mkdir(); (p/'control').mkdir()
   if marker: (p/'control/model-approved').touch()
   mock=p/'mock'; mock.write_text('#!/bin/sh\nn=0; test ! -f "'+d+'/count" || n=$(cat "'+d+'/count")\nn=$((n+1)); echo "$n" > "'+d+'/count"\nif test "$n" = 1; then '+first+'; else '+second+'; fi\n'); mock.chmod(0o700)
   sh=quota_retry_patch(OLD).replace('timeout 75 /native/agy',str(mock)).replace('/result/',d+'/result/').replace('/control/',d+'/control/').replace('sleep 2','sleep 0')
   q=subprocess.run(['sh','-ec',sh],capture_output=True,text=True)
   self.assertEqual(q.returncode,rc,q.stderr); self.assertEqual(int((p/'count').read_text()),expected)
 def test_success(self): self.scenario('exit 0','exit 99',1)
 def test_retry(self): self.scenario('echo unexpected EOF >&2; exit 1','exit 0',2)
 def test_bounded(self): self.scenario('echo unexpected EOF >&2; exit 1','echo unexpected EOF >&2; exit 1',2,1)
 def test_auth(self): self.scenario('echo invalid_grant unexpected EOF >&2; exit 1','exit 0',1,1)
 def test_unknown(self): self.scenario('exit 1','exit 0',1,1)
 def test_release(self): self.scenario('echo unexpected EOF >&2; exit 1','exit 0',1,1,True)
 def test_anchor(self):
  with self.assertRaises(RuntimeError): quota_retry_patch('unknown')
