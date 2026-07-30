from __future__ import annotations

import unittest
from unittest.mock import patch

import core.mitm_addon as mitm_addon
import core.server as server
from scripts import healthcheck


class BossScopeTests(unittest.TestCase):
    def test_runtime_loads_only_boss(self):
        self.assertEqual([plugin.name for plugin in mitm_addon.PLUGINS], ["boss"])
        self.assertEqual(list(server.PLUGINS), ["boss"])

    def test_healthcheck_rejects_other_targets(self):
        with patch("sys.argv", ["healthcheck.py", "other"]):
            self.assertEqual(healthcheck.main(), 1)


if __name__ == "__main__":
    unittest.main()
