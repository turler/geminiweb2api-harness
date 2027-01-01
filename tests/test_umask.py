"""The suite must not depend on the caller's umask; the harness must still refuse loose modes."""
import os
from offline import GOOD, Offline, batch, tool

class Umask(Offline):
    def setUp(self):
        self.addCleanup(os.umask,os.umask(0o002))
        super().setUp()

    def test_fixtures_ignore_group_writable_umask(self):
        self.assertEqual(self.observe([batch(tool()),GOOD],'DONE',2),0)

    def test_group_writable_output_is_refused(self):
        loose=self.base/'loose'
        loose.mkdir()
        loose.chmod(0o775)
        self.observe([],'OUTPUT_INVALID',0,catalog=[],output=loose/'p.md',pre=True)

    def test_group_writable_config_is_refused(self):
        self.cfg.parent.chmod(0o775)
        self.observe([],'CONFIG_UNAVAILABLE',0,catalog=[])
