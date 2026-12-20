#!/usr/bin/env python3
"""Official Mobile catalog admission and user-choice contracts; no plugin install or pairing."""
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.environ.get("HERMES_SRC", "/opt/hermes"))
from hermes_cli import default_plugins as defaults

NAME = "hermes-mobile-app-connector"


class MobileDefaults(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.entry = SimpleNamespace(name=NAME, category="platform", default=True, tier="official")

    def config(self, text):
        (self.home / "config.yaml").write_text(text)

    def test_official_default_is_admitted_without_admitting_community_defaults(self):
        community = SimpleNamespace(name="hermes-mobile", category="platform", default=True, tier="community")
        optional = SimpleNamespace(name="optional", category="platform", default=False, tier="official")
        with patch.object(defaults, "_runs_here", return_value=True), patch.object(defaults, "_core_still_ships", return_value=False):
            self.assertEqual(defaults._filter_defaults([self.entry, community, optional]), [self.entry])

    def test_lazy_install_policy_is_respected(self):
        self.config("security:\n  allow_lazy_installs: false\n")
        self.assertEqual(defaults.fetch_policy(self.home), "denied")
        self.config("security:\n  allow_lazy_installs: true\n")
        with patch.dict(os.environ, {"HERMES_DISABLE_LAZY_INSTALLS": "1"}):
            self.assertEqual(defaults.fetch_policy(self.home), "denied")

    def test_disabled_and_previously_removed_default_stay_settled(self):
        self.config("plugins:\n  disabled:\n    - " + NAME + "\n")
        self.assertTrue(defaults._settled(self.home, self.entry))
        self.config("_default_plugins_installed:\n  - " + NAME + "\n")
        self.assertIn(NAME, defaults._recorded(self.home))

    def test_recorded_removal_does_not_call_installer(self):
        self.config("_default_plugins_installed:\n  - " + NAME + "\n")
        installer = Mock(return_value={"ok": True})
        with patch("hermes_cli.left_core_migration.migrate._install_into", return_value=installer):
            result = defaults.install_defaults(self.home, entries=[self.entry], say=lambda _: None)
        installer.assert_not_called()
        self.assertEqual(result["installed"], [])
        self.assertFalse((self.home / "plugins" / NAME).exists())

    def test_download_failure_stays_owed_and_does_not_pair_or_grant_access(self):
        self.config("security:\n  allow_lazy_installs: true\n")
        installer = Mock(return_value={"ok": False, "error": "synthetic catalog unavailable"})
        with patch("hermes_cli.left_core_migration.migrate._install_into", return_value=installer):
            result = defaults.install_defaults(self.home, entries=[self.entry], say=lambda _: None)
        self.assertEqual(result["installed"], [])
        self.assertEqual(result["owed"], [NAME])
        self.assertNotIn(NAME, defaults._recorded(self.home))
        self.assertFalse((self.home / "plugin-data").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
