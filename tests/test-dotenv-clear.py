"""03-woow-dotenv (Podman): a provider key cleared on the settings page is removed (0.23.6-quadlet.2).

The settings page removes the hermes.env line; the unit then starts without the variable. Up to
v0.23.6-woow2 the hook skipped an empty value, so the copy in /opt/data/.env (and OpenRouter's copy in
config.yaml's model routes) stayed in use. Now the copy is removed while it still has the value the
hook wrote; a key changed in the dashboard since then, or only ever set there, is kept. Same rule as
the HA add-on 0.1.20 (hermes/test/test-dotenv-clear.py there). The real hook runs with /opt/data
moved under a temp root and chown stubbed. Only synthetic values.
"""
import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / 'container/rootfs/etc/cont-init.d/03-woow-dotenv'
KEYS = ('MINIMAX_API_KEY', 'OPENROUTER_API_KEY', 'LITELLM_API_KEY', 'GITHUB_TOKEN')
ROUTES = '''model_routes:
          "@openai:gpt-4o":
            model: openai/gpt-4o
            base_url: https://openrouter.ai/api/v1
            api_key: {key}
          "glm-5":
            model: z-ai/glm-5
            base_url: https://openrouter.ai/api/v1
            api_key: "{key}"
          custom:
            api_key: synthetic-user-route
'''


class Box:
    def __init__(self, root):
        self.root = Path(root)
        self.data = self.root / 'opt/data'
        self.data.mkdir(parents=True)
        bindir = self.root / 'bin'
        bindir.mkdir()
        (bindir / 'chown').write_text('#!/bin/sh\nexit 0\n')
        (bindir / 'chown').chmod(0o700)
        text = HOOK.read_text().replace('#!/command/with-contenv bash', '#!/bin/bash')
        assert 'DATA=/opt/data' in text
        self.script = self.root / 'hook.sh'
        self.script.write_text(text.replace('DATA=/opt/data', f'DATA={self.data}'))
        self.base = {k: v for k, v in os.environ.items() if k not in KEYS}
        self.base['PATH'] = f'{bindir}:/usr/bin:/bin'

    def start(self, **keys):
        env = dict(self.base, **keys)
        result = subprocess.run(['/bin/bash', str(self.script)], env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        return result.stdout + result.stderr

    def dotenv(self):
        path = self.data / '.env'
        return dict(l.split('=', 1) for l in path.read_text().splitlines() if '=' in l) if path.exists() else {}

    def edit(self, key, value):
        path = self.data / '.env'
        lines = [l for l in path.read_text().splitlines() if not l.startswith(f'{key}=')]
        path.write_text('\n'.join(lines + [f'{key}={value}', '']))


class ClearRemoves(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.box = Box(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_then_cleared_removes_all_four(self):
        values = {k: f'synthetic-{k.lower()}' for k in KEYS}
        self.box.start(**values)
        for k, v in values.items():
            self.assertEqual(self.box.dotenv()[k], v)
        log = self.box.start()
        for k in KEYS:
            self.assertNotIn(k, self.box.dotenv())
            self.assertIn(f'removed {k}', log)
        self.assertEqual(list((self.box.data / '.woow-dotenv').iterdir()), [])
        for v in values.values():
            self.assertNotIn(v, log)

    def test_openrouter_routes_lose_the_same_value_only(self):
        cfg = self.box.data / 'config.yaml'
        cfg.write_text(ROUTES.format(key='synthetic-or'))
        cfg.chmod(0o640)
        self.box.start(OPENROUTER_API_KEY='synthetic-or')
        log = self.box.start()
        text = cfg.read_text()
        self.assertNotIn('synthetic-or', text)
        self.assertEqual(text.count('api_key: __OPENROUTER_API_KEY__'), 2)
        self.assertIn('api_key: synthetic-user-route', text)
        self.assertIn('from 2 model routes', log)
        self.assertEqual(oct(cfg.stat().st_mode & 0o777), '0o640')

    def test_routes_with_another_key_are_not_touched(self):
        cfg = self.box.data / 'config.yaml'
        cfg.write_text(ROUTES.format(key='synthetic-first-install'))
        self.box.start(OPENROUTER_API_KEY='synthetic-later')
        self.box.start()
        self.assertIn('synthetic-first-install', cfg.read_text())

    def test_changed_in_the_dashboard_is_kept(self):
        cfg = self.box.data / 'config.yaml'
        cfg.write_text(ROUTES.format(key='synthetic-or'))
        self.box.start(OPENROUTER_API_KEY='synthetic-or')
        self.box.edit('OPENROUTER_API_KEY', 'synthetic-dashboard')
        log = self.box.start()
        self.assertEqual(self.box.dotenv()['OPENROUTER_API_KEY'], 'synthetic-dashboard')
        self.assertIn('kept OPENROUTER_API_KEY', log)
        self.assertIn('synthetic-or', cfg.read_text())
        self.box.start()
        self.assertEqual(self.box.dotenv()['OPENROUTER_API_KEY'], 'synthetic-dashboard')

    def test_dashboard_only_key_is_never_touched(self):
        (self.box.data / '.env').write_text('GITHUB_TOKEN=%s\n' % 'dummy-dashboard-only')
        log = self.box.start()
        self.assertEqual(self.box.dotenv()['GITHUB_TOKEN'], 'dummy-dashboard-only')
        self.assertNotIn('GITHUB_TOKEN', log)

    def test_upgrade_from_woow2_with_the_line_already_removed(self):
        (self.box.data / '.env').write_text('LITELLM_API_KEY=%s\nOTHER=keep\n' % 'dummy-old')
        applied = self.box.data / '.woow-dotenv'
        applied.mkdir()
        (applied / 'LITELLM_API_KEY').write_text(hashlib.sha256(b'dummy-old').hexdigest() + '\n')
        self.box.start()
        self.assertEqual(self.box.dotenv(), {'OTHER': 'keep'})


if __name__ == '__main__':
    unittest.main()
