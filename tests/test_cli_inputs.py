"""CLI validation must finish before the first connection attempt."""
import contextlib
import io
import unittest
from unittest.mock import patch
from mcp_apps_preview.__main__ import main


class CLIInputs(unittest.TestCase):
    def test_invalid_input(self):
        cases = [
            ["lint", "--call", "run", "{"],
            ["lint", "--call", "run", "[]"],
            ["lint", "--call", "run", '{"x":NaN}'],
            ["lint", "--call", "run", "{}", "--call", "run", "{}"],
            ["serve", "--port", "-1"],
            ["serve", "--port", "65536"],
            ["lint", "--header", "missing-colon"],
        ]
        with patch("mcp_apps_preview.__main__.open_client") as connect:
            for args in cases:
                with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as e:
                        main([*args, "--stdio", "fixture"])
                    self.assertEqual(e.exception.code, 2)
                    self.assertIn("error:", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
            connect.assert_not_called()
