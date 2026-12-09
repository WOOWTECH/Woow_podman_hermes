"""The extra Paseo origin cannot widen the plugin's trusted browser origins.

Ported from the Home Assistant add-on's hermes/test/test-paseo-origin.py (container/patches/
PROVENANCE), with HA's paseo_ingress_url cases unchanged. The same cases also run through
scripts/render-args.sh's hermes_origin, which install.sh uses to refuse a bad HERMES_PASEO_EXTRA_ORIGIN
before the boot hook would: the two implementations must agree. Needs python3 and bash.

    python3 tests/test-paseo-origin.py
"""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

REPO = Path(__file__).resolve().parents[1]
FILE = REPO / 'container/rootfs/opt/woow/paseo_origin.py'
spec = importlib.util.spec_from_file_location('paseo_origin', FILE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
# The Cockpit settings page (app settings engine + config/settings.json) writes HERMES_DASHBOARD_PUBLIC_URL, the
# Paseo adapter's primary origin, without running install.sh. Its public_url field takes hermes_origin's grammar
# without the optional trailing slash, so the next install or upgrade never refuses a value it wrote, and it agrees
# with the boot hook on the cases below.
spec = importlib.util.spec_from_file_location('woow_app_settings', REPO / 'scripts/lib/woow_app_settings.py')
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)
MANIFEST = engine.validate_manifest(json.loads((REPO / 'config/settings.json').read_text(encoding='utf-8')))
PUBLIC_URL = next(field for field in MANIFEST['fields'] if field['key'] == 'public_url')


def settings_page(value):
    """The value the settings page stores for public_url (surrounding blanks trimmed), or raises engine.Refusal."""
    return engine.normalize(PUBLIC_URL, value, reserved=frozenset(), outside=frozenset())

VALID = ('https://ha.example', 'http://homeassistant.local:8123', 'http://[::1]:8123',
         'https://hermes-openclaw.woowtech.io', 'http://127.0.0.1:19119', 'http://localhost:19119')
INVALID = ('', '*', 'https://*.example', 'https://user:secret@ha.example',
           'https://ha.example/api/hassio_ingress/token', 'https://ha.example/?a=b',
           'https://ha.example/#x', 'javascript:alert(1)', '//ha.example',
           ' https://ha.example', 'https://ha.example\n', 'https://ha.example:bad',
           'https://ha.example:99999', 'https://ha.example\\evil',
           'https://ha.example?', 'https://ha.example#', 'https://ha.example:',
           'https://ha.example:0', 'https://bad..example', 'https://ha%2eexample',
           'ftp://ha.example', 'https://ha.example//', 'https://ha.example/hermes')


def shell_origin(value):
    """scripts/render-args.sh hermes_origin <value>: (exit code, output)."""
    script = 'set -u; ql_die() { exit 9; }; ql_warn() { :; }; . "$1"; hermes_origin "$2"'
    result = subprocess.run(['bash', '-c', script, 'bash', str(REPO / 'scripts/render-args.sh'), value],
                            text=True, capture_output=True)
    return result.returncode, result.stdout


class OriginTests(unittest.TestCase):
    def test_accepts_exact_http_https_and_ipv6_origins(self):
        for value in VALID:
            self.assertEqual(module.canonical_origin(value), value)
            self.assertEqual(module.canonical_origin(value + '/'), value)

    def test_rejects_credentials_paths_wildcards_and_ambiguous_urls(self):
        for value in INVALID:
            with self.subTest(value=value), self.assertRaises(ValueError):
                module.canonical_origin(value)

    def test_install_sh_agrees_with_the_boot_hook(self):
        for value in VALID:
            for variant in (value, value + '/'):
                with self.subTest(value=variant):
                    self.assertEqual(shell_origin(variant), (0, value))
        for value in INVALID:
            with self.subTest(value=value):
                self.assertNotEqual(shell_origin(value)[0], 0)

    def test_settings_page_agrees(self):
        # Exact origins only, written as they are: no trailing slash (install.sh and the hook would drop one,
        # the page refuses it instead), and a value with surrounding blanks is stored trimmed.
        for value in VALID:
            with self.subTest(value=value):
                self.assertEqual(settings_page(value), value)
                with self.assertRaises(engine.Refusal):
                    settings_page(value + '/')
        for value in INVALID:
            with self.subTest(value=value):
                try:
                    stored = settings_page(value)
                except engine.Refusal:
                    continue
                self.assertIn(stored, VALID)
                self.assertEqual(module.canonical_origin(stored), stored)
        for value in ('https://hermes.example.com/hermes', 'https://ha.example:65536', 'https://ha.example:08080'):
            with self.subTest(value=value), self.assertRaises(engine.Refusal):
                settings_page(value)

    def test_invalid_input_is_not_echoed(self):
        secret = 'https://user:unique-test-secret@ha.example'
        result = subprocess.run([sys.executable, str(FILE)], input=secret, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('unique-test-secret', result.stdout + result.stderr)
        self.assertIn('HERMES_PASEO_EXTRA_ORIGIN', result.stderr)


if __name__ == '__main__':
    unittest.main()
