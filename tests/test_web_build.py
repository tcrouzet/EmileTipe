"""Vérifie que les pages du site chargent les fichiers du même build."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.build_web import version_page


class WebBuildTest(unittest.TestCase):
    """Utilise des pages temporaires sans dépendre des données Kepler."""

    def test_versions_local_resources_without_altering_other_links(self):
        """Un nouveau build remplace le timestamp et conserve les autres paramètres."""
        with TemporaryDirectory() as directory:
            web = Path(directory)
            for name in ("app.js", "styles.css", "curve.svg", "curve.csv", "curves.html"):
                (web / name).touch()
            page = web / "index.html"
            page.write_text(
                '<script src="app.js?v=old"></script>\n'
                '<link href="styles.css" rel="stylesheet">\n'
                '<img src="curve.svg"><a href="curve.csv">CSV</a>\n'
                '<a href="curves.html?mode=zoom&amp;v=old#fig">Courbes</a>\n'
                '<a href="#notes">Notes</a><img src="https://example.org/a.svg">', encoding="utf-8",
            )
            version_page(page, 123)
            version_page(page, 456)
            self.assertEqual(
                page.read_text(encoding="utf-8"),
                '<script src="app.js?v=456"></script>\n'
                '<link href="styles.css?v=456" rel="stylesheet">\n'
                '<img src="curve.svg?v=456"><a href="curve.csv?v=456">CSV</a>\n'
                '<a href="curves.html?mode=zoom&amp;v=456#fig">Courbes</a>\n'
                '<a href="#notes">Notes</a><img src="https://example.org/a.svg">',
            )
