"""Régénère le site à partir des données locales, puis versionne ses liens."""

import re
import shutil
import subprocess
import time
from html import escape, unescape
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from script import config, export_example_star, export_official_dashboard
from script.dataset.common import BENCHMARK_DIR


LINK = re.compile(r'''\b(src|href)=(['"])([^'"]+)\2''')
REPOSITORY = "https://github.com/tcrouzet/EmileTipe/blob/main/"


def version_page(page: Path, timestamp: int) -> None:
    """Ajoute le même timestamp aux ressources et pages locales, sans toucher aux liens externes."""
    def version_link(match: re.Match) -> str:
        """Remplace la version précédente en gardant les autres paramètres et l'ancre."""
        attribute, quote, value = match.groups()
        url = urlsplit(unescape(value))
        if url.scheme or url.netloc or not url.path or url.path.startswith("/"):
            return match[0]
        path = url.path
        # Les liens du README partent de la racine du dépôt, ceux du site de web/.
        if page.name == "readme.html":
            path = path.removeprefix("web/")
            if path.startswith(("script/", "tools/", "data/", "docs/")):
                target = REPOSITORY + urlunsplit(("", "", path, url.query, url.fragment))
                return f"{attribute}={quote}{escape(target)}{quote}"
        if not (page.parent / path).is_file():
            return match[0]
        query = [(key, val) for key, val in parse_qsl(url.query, keep_blank_values=True) if key != "v"]
        query.append(("v", str(timestamp)))
        target = urlunsplit(("", "", path, urlencode(query), url.fragment))
        return f"{attribute}={quote}{escape(target)}{quote}"

    html = page.read_text(encoding="utf-8")
    page.write_text(LINK.sub(version_link, html), encoding="utf-8")


def render_documentation(web: Path) -> None:
    """Convertit le README en HTML, en laissant le Markdown intact."""
    html = subprocess.run(
        ["pandoc", "README.md", "--from=gfm", "--standalone", "--css=styles.css",
         "--metadata", "pagetitle=Documentation EmileTipe", "--metadata", "lang=fr"],
        cwd=config.PROJECT_ROOT, check=True, text=True, stdout=subprocess.PIPE,
    ).stdout
    html = html.replace('<body>', '<body class="documentation">\n  <nav><a href="index.html">Accueil</a></nav>', 1)
    (web / "readme.html").write_text(html, encoding="utf-8")


def main() -> None:
    """Exporte les exemples, reprend les scores disponibles et marque le build."""
    if not shutil.which("pandoc"):
        raise SystemExit("Pandoc est requis pour générer la documentation HTML.")

    from tools.export_prepared_curves import export_curves

    web = config.PROJECT_ROOT / "web"
    export_curves(BENCHMARK_DIR)
    export_example_star.main()
    if all(path.is_file() for path in export_official_dashboard.RESULT_INPUTS):
        export_official_dashboard.main()
    elif not (web / "results.json").is_file():
        raise SystemExit("Résultats BLS absents : calcule d'abord les scores du tableau de bord.")
    else:
        print("Scores d’évaluation absents dans data/ : derniers résultats du tableau de bord conservés.")
    render_documentation(web)
    timestamp = time.time_ns() // 1_000_000
    for page in web.glob("*.html"):
        version_page(page, timestamp)
    print(f"Site généré : http://127.0.0.1:8000/curves.html?v={timestamp}")


if __name__ == "__main__":
    main()
