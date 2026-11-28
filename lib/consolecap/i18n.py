"""Strings for notifications and the player's on-screen messages.

Same rules as Omarchy's Commons.Translations: the language comes from
~/.config/omarchy/language, a missing string falls back to the base language,
then to English, then to the key.
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIRECTORY = os.path.join(ROOT, "i18n")


def language():
    path = os.environ.get("OMARCHY_LANGUAGE_FILE") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "omarchy", "language")
    try:
        with open(path, encoding="utf-8") as handle:
            code = handle.readline().strip()
    except OSError:
        return "en"
    return code if re.fullmatch(r"[a-z]{2,3}(-[A-Za-z]{2})?", code) else "en"


def _catalog(code, directory):
    try:
        with open(os.path.join(directory, code + ".json"), encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class Strings:
    def __init__(self, code=None, directory=DIRECTORY):
        code = code or language()
        layers = [_catalog("en", directory)]
        base = code.split("-")[0]
        if base != "en" and base != code:
            layers.append(_catalog(base, directory))
        if code != "en":
            layers.append(_catalog(code, directory))
        self.strings = {}
        for layer in layers:
            for key, value in layer.items():
                if isinstance(value, str) and value:
                    self.strings[key] = value

    def t(self, key, *args):
        text = self.strings.get(key, key)
        for i, arg in enumerate(args, 1):
            text = text.replace("%" + str(i), str(arg))
        return text
