"""Fixture checks for full immutable test discovery without Git mutation."""
import unittest
from unittest.mock import patch

import verify_full_pilot_archive as suite


class FullArchiveDiscoveryTest(unittest.TestCase):
    def test_select_only_exact_pilot_modules(self):
        tree=b"prototype/tests/test_pilot_z.py\0prototype/tests/test_pilot_a.py\0prototype/tests/other.py\0prototype/tests/sub/test_pilot_nested.py\0prototype/tests/test_pilot_bad-name.py\0"
        self.assertEqual(suite.modules_from_tree(tree),("test_pilot_a","test_pilot_z"))
        for invalid in (b"",b"prototype/tests/test_other.py\0",b"prototype/tests/test_pilot_a.py\0prototype/tests/test_pilot_a.py\0"):
            with self.assertRaises(ValueError):
                suite.modules_from_tree(invalid)

    def test_requires_full_revision_and_exact_git_tree(self):
        with patch.object(suite.subprocess,"check_output",return_value=b"prototype/tests/test_pilot_fixture.py\0") as tree:
            with self.assertRaises(ValueError):
                suite.exact_modules("main")
            self.assertEqual(suite.exact_modules("a"*40),("test_pilot_fixture",))
            tree.assert_called_once_with(["git","ls-tree","-r","--name-only","-z","a"*40,"--","prototype/tests"],cwd=suite.ROOT)


if __name__=="__main__":
    unittest.main()
