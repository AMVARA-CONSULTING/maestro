"""Guard: Discord list prompts starting with '-' must not be CLI flags."""

from __future__ import annotations

import unittest

from maestro.cursor_agent import prompt_argv


class PromptArgvTests(unittest.TestCase):
    def test_dash_prompt_follows_end_of_options(self) -> None:
        prompt = "- McDonalds checklist\n- fries"
        argv = prompt_argv(workspace="/tmp/ws", prompt=prompt)
        self.assertEqual(argv[0], "--workspace")
        self.assertEqual(argv[1], "/tmp/ws")
        self.assertEqual(argv[2], "--")
        self.assertEqual(argv[3], prompt)
        # Commander must not see the prompt as the option token.
        self.assertFalse(argv[3].startswith("--workspace"))
        self.assertEqual(argv.index("--"), 2)


if __name__ == "__main__":
    unittest.main()
