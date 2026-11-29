import os
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hotseat import tls


class TlsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_uses_the_first_system_bundle_that_exists(self) -> None:
        present = self.root / "present.pem"
        present.write_text("")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SSL_CERT_FILE", None)
            found = tls.find_ca_bundle([str(self.root / "missing.pem"), str(present)])
        self.assertEqual(found, present)

    def test_ssl_cert_file_wins_when_it_exists(self) -> None:
        override = self.root / "override.pem"
        override.write_text("")
        system = self.root / "system.pem"
        system.write_text("")
        with mock.patch.dict(os.environ, {"SSL_CERT_FILE": str(override)}):
            self.assertEqual(tls.find_ca_bundle([str(system)]), override)

    def test_context_still_verifies_when_no_bundle_is_found(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SSL_CERT_FILE", None)
            context = tls.system_context([str(self.root / "missing.pem")])
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)


if __name__ == "__main__":
    unittest.main()
