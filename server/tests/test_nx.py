import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import nx_metadata as nx
import titledb


class TestNX(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(nx.parse_versions(b"id|version\n0100000000010800|12\n0100000000011801|3"), {"0100000000010000"})
        self.assertEqual(nx.parse_names(b'{"0100000000010000":{"Game Name":" Example "}}'), {"0100000000010000": "Example"})

    def test_priority(self):
        with patch.object(titledb, "_ensure_us", return_value={nx.LAYTON: {"iconUrl":"primary"}}):
            self.assertEqual(titledb.get_icon_url(nx.LAYTON), "primary")

    def test_cache(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(nx, "ROOT", Path(tmp)), patch.object(nx, "enabled", True), patch.object(nx, "fetch", return_value=b"<html>"):
            nx.download(nx.LAYTON)
            self.assertIsNone(nx.load_icon(nx.LAYTON))
            self.assertIsNone(nx.icon("../bad"))
            with patch.object(nx, "fetch", return_value=b"\xff\xd8\xffimage\xff\xd9"):
                nx.download(nx.LAYTON)
            self.assertEqual(nx.icon(nx.LAYTON), "/api/nx-icons/" + nx.LAYTON)
            with patch.object(nx, "enabled", False):
                self.assertIsNone(nx.icon(nx.LAYTON))
