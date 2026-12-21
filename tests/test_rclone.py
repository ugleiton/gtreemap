import base64
import json
import unittest

from gtreemap.application.ports import TrashFailed
from gtreemap.infrastructure.rclone import error_lines, parse_authorize_token, pick_entry, split_parent

TOKEN = '{"access_token":"AT","token_type":"Bearer","refresh_token":"RT"}'


def output(block: str) -> str:
    return f"NOTICE: Got code\nPaste the following into your remote machine --->\n{block}\n<---End paste\n"


class ParseAuthorizeTokenTest(unittest.TestCase):
    def test_new_format_base64(self):
        blob = base64.urlsafe_b64encode(json.dumps({"token": TOKEN}).encode()).decode().rstrip("=")
        self.assertEqual(parse_authorize_token(output(blob)), TOKEN)

    def test_old_format_json(self):
        self.assertEqual(parse_authorize_token(output(TOKEN)), TOKEN)

    def test_missing_or_invalid(self):
        self.assertEqual(parse_authorize_token("sem token"), "")
        self.assertEqual(parse_authorize_token(output("!!!")), "")


class ErrorLinesTest(unittest.TestCase):
    def test_keeps_errors_without_timestamp(self):
        text = ("2026/12/19 23:48:35 NOTICE: ok\n"
                "2026/12/19 23:48:35 CRITICAL: Failed to create file system: Error 401\n"
                "2026/12/19 23:48:36 ERROR : arquivo: falhou\n")
        self.assertEqual(error_lines(text),
                         "CRITICAL: Failed to create file system: Error 401\nERROR : arquivo: falhou")


class SplitParentTest(unittest.TestCase):
    def test_nested_and_top_level(self):
        self.assertEqual(split_parent("gdrive:a/b/__pycache__"), ("gdrive:a/b", "__pycache__"))
        self.assertEqual(split_parent("gdrive:a/"), ("gdrive:", "a"))
        self.assertEqual(split_parent("gdrive:pasta com espaço/x"), ("gdrive:pasta com espaço", "x"))

    def test_root_has_no_name(self):
        self.assertEqual(split_parent("gdrive:"), ("gdrive:", ""))


class PickEntryTest(unittest.TestCase):
    def test_finds_by_name_with_id(self):
        entries = [{"Name": "src", "ID": "1"}, {"Name": "__pycache__", "ID": "2", "IsDir": True}]
        self.assertEqual(pick_entry(entries, "__pycache__")["ID"], "2")
        self.assertIsNone(pick_entry(entries, "node_modules"))

    def test_refuses_duplicate_names(self):
        entries = [{"Name": "x", "ID": "1"}, {"Name": "x", "ID": "2"}]
        with self.assertRaises(TrashFailed):
            pick_entry(entries, "x")


if __name__ == "__main__":
    unittest.main()
