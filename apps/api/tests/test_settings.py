"""Tests for the service's configuration. Run from packages/engine: python -m unittest discover -s ../../apps/api/tests."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from settings import DEFAULT_ORIGINS, Settings, SettingsError  # noqa: E402


def load(**env: str) -> Settings:
    """Settings read from exactly this environment, whatever the machine running the test has set."""
    with mock.patch.dict(os.environ, env, clear=True):
        return Settings.from_environment()


class SettingsTests(unittest.TestCase):
    def test_defaults_serve_local_development_and_the_live_site(self):
        settings = load()
        self.assertEqual(settings.origins, tuple(DEFAULT_ORIGINS.split(",")))
        self.assertEqual(settings.max_concurrent, 1)
        self.assertIsNone(settings.origin_regex)

    def test_origins_are_trimmed_and_a_trailing_slash_is_forgiven(self):
        settings = load(LOGITLAB_ORIGINS=" https://a.example/ , https://b.example:8443 ,")
        self.assertEqual(settings.origins, ("https://a.example", "https://b.example:8443"))

    def test_an_origin_with_a_path_or_a_wildcard_is_refused(self):
        for bad in ("https://a.example/app", "*", "https://*.example.com", "a.example", "ftp://a.example"):
            with self.subTest(bad=bad), self.assertRaises(SettingsError):
                load(LOGITLAB_ORIGINS=bad)

    def test_no_origin_at_all_is_refused(self):
        with self.assertRaises(SettingsError):
            load(LOGITLAB_ORIGINS=" , ")

    def test_a_pattern_alone_is_enough(self):
        settings = load(LOGITLAB_ORIGINS="", LOGITLAB_ORIGIN_REGEX=r"https://logitlab-[a-z0-9]+\.vercel\.app")
        self.assertEqual(settings.origins, ())

    def test_a_pattern_that_allows_every_site_or_is_broken_is_refused(self):
        for bad in (".*", "^.+$", "(unclosed"):
            with self.subTest(bad=bad), self.assertRaises(SettingsError):
                load(LOGITLAB_ORIGIN_REGEX=bad)

    def test_numbers_are_checked(self):
        self.assertEqual(load(LOGITLAB_MAX_CONCURRENT="2").max_concurrent, 2)
        self.assertEqual(load(LOGITLAB_MAX_CONCURRENT="").max_concurrent, 1)
        for name in ("LOGITLAB_MAX_CONCURRENT", "LOGITLAB_QUEUE_SECONDS"):
            for bad in ("two", "0", "-1", "9999"):
                with self.subTest(name=name, bad=bad), self.assertRaises(SettingsError):
                    load(**{name: bad})


if __name__ == "__main__":
    unittest.main()
