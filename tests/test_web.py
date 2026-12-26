import re
import unittest
from collections import Counter

from idotcontrol.server import WEB

PAGE = (WEB / "index.html").read_text(encoding="utf-8")
SCRIPTS = {path.name: path.read_text(encoding="utf-8") for path in WEB.glob("*.js")}


class InterfaceTests(unittest.TestCase):
    """What can be checked without a browser."""

    def test_every_script_is_loaded_once(self):
        self.assertEqual(sorted(re.findall(r'<script src="/static/(.+?)">', PAGE)), sorted(SCRIPTS))

    def test_scripts_do_not_replace_names_of_each_other(self):
        # They share one scope, where a second function of the same name silently wins.
        names = Counter(
            name
            for text in SCRIPTS.values()
            for name in re.findall(r"^(?:async )?(?:function|const|let) (\w+)", text, flags=re.M)
        )
        self.assertEqual([name for name, count in names.items() if count > 1], [])

    def test_scripts_only_use_parts_the_page_has(self):
        parts = re.findall(r'\bid="([\w-]+)"', PAGE)
        self.assertEqual([name for name, count in Counter(parts).items() if count > 1], [])
        for script, text in SCRIPTS.items():
            for name in set(re.findall(r'(?:\$|\bvalue|\bnumber|\bchecked)\("([\w-]+)"\)', text)):
                with self.subTest(script=script, name=name):
                    self.assertIn(name, parts)
