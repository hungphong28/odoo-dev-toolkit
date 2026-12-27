import unittest
from test_native_quota_retry_v050 import Test as QuotaFixture

class ResetRegression(unittest.TestCase):
    def scenario(self,*args,**kwargs):
        return QuotaFixture().scenario(*args,**kwargs)
    def test_reset_retry(self):
        self.scenario('echo connection reset by peer >&2; exit 1','exit 0',2)
    def test_reset_bounded(self):
        self.scenario('echo connection reset by peer >&2; exit 1','echo connection reset by peer >&2; exit 1',2,1)
    def test_reset_denied_auth_quota(self):
        for error in ('401','403','429','token has expired','invalid_grant','certificate'):
            with self.subTest(error=error):
                self.scenario('echo '+error+' connection reset by peer >&2; exit 1','exit 0',1,1)
    def test_reset_no_retry_after_release(self):
        self.scenario('echo connection reset by peer >&2; exit 1','exit 0',1,1,True)
