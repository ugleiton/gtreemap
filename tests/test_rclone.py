import base64
import json
import unittest

from gtreemap.infrastructure.rclone import error_lines, parse_authorize_token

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


if __name__ == "__main__":
    unittest.main()
