# SPDX-License-Identifier: GPL-3.0-or-later
"""The translation catalogs: complete, consistent and compiled."""
import ast
import gettext
import glob
import os
import re
import unittest

from support import ROOT, load_app

app = load_app()
CATALOGS = sorted(glob.glob(os.path.join(ROOT, "locale", "*", "LC_MESSAGES", "drivedeck.po")))
PLACEHOLDER = re.compile(r"\{[a-z_]+\}|%[sd]|%\d")
SAME_EVERYWHERE = {"CPU", "GPU", "…"}   # written the same in every language
QML_CALL = re.compile(r'\btrad\(\s*("(?:[^"\\\n]|\\.)*")\s*\)')


def read_po(path):
    """{msgid: msgstr} of a catalog without plural forms or contexts (the only kind used here)."""
    entries, key, target = {}, None, None
    parts = {"id": "", "str": ""}
    with open(path, encoding="utf-8") as f:
        for line in f.read().split("\n") + [""]:
            line = line.strip()
            if line.startswith("msgid "):
                target, key = "id", True
                parts = {"id": ast.literal_eval(line[6:]), "str": ""}
            elif line.startswith("msgstr "):
                target = "str"
                parts["str"] = ast.literal_eval(line[7:])
            elif line.startswith('"') and target:
                parts[target] += ast.literal_eval(line)
            elif not line and key:
                if parts["id"]:
                    entries[parts["id"]] = parts["str"]
                key, target = None, None
    return entries


class Catalogs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogs = {path.split(os.sep)[-3]: read_po(path) for path in CATALOGS}

    def test_all_languages_are_there(self):
        self.assertEqual(sorted(self.catalogs),
                         ["de", "es", "fr", "it", "ja", "nl", "pl", "pt_BR", "ru", "tr", "zh_CN", "zh_TW"])

    def test_same_texts_in_every_language(self):
        reference = set(self.catalogs["de"])
        for language, entries in self.catalogs.items():
            self.assertEqual(set(entries), reference, language)

    def test_nothing_is_empty_and_placeholders_survive(self):
        for language, entries in self.catalogs.items():
            for text, translation in entries.items():
                self.assertTrue(translation, (language, text))
                self.assertEqual(sorted(PLACEHOLDER.findall(translation)), sorted(PLACEHOLDER.findall(text)),
                                 (language, text))

    def test_compiled_files_match_their_sources(self):
        for path in CATALOGS:
            with open(path[:-3] + ".mo", "rb") as f:
                compiled = gettext.GNUTranslations(f)
            entries = read_po(path)
            table = {key: value for key, value in compiled._catalog.items() if key}   # type: ignore[attr-defined]
            self.assertEqual(table, entries, path + " : run msgfmt again")

    def test_every_text_of_the_program_is_translated(self):
        used = set()
        with open(os.path.join(ROOT, "drivedeck.py"), encoding="utf-8") as f:
            for node in ast.walk(ast.parse(f.read())):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args \
                        and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    used.add(node.args[0].value)
        used.update(ast.literal_eval(match) for match in QML_CALL.findall(app.QML))
        self.assertGreater(len(used), 300, "the search for texts no longer works")
        missing = sorted(text for text in used - SAME_EVERYWHERE if text and text not in self.catalogs["de"])
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
