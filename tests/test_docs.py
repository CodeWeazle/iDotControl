import re
import unittest
from pathlib import Path

from idotcontrol import __version__
from idotcontrol.display import Display
from idotcontrol.link import SimulatedLink
from idotcontrol.monitor import LABELS
from idotcontrol.server import Controller, create_app

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "docs"
PAGES = sorted(DOCS.glob("*.md"))
WITH_HEADER = [*PAGES, *sorted(ROOT.glob("*.md"))]


def text_of(page):
    return page.read_text(encoding="utf-8")


def anchors(page):
    """The names under which GitHub makes the headings of a page available."""
    prose = re.sub(r"```.*?```", "", text_of(page), flags=re.S)
    headings = re.findall(r"^#+ (.+)$", prose, flags=re.M)
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


class DocumentationTests(unittest.TestCase):
    def test_every_page_starts_with_the_logo(self):
        for page in WITH_HEADER:
            path = "images" if page.parent == DOCS else "docs/images"
            with self.subTest(page.name):
                self.assertTrue(
                    text_of(page).startswith(
                        f'<div align="center">\n  <img src="{path}/magiccode-logo.svg" alt="MagicCode"'
                    )
                )

    def test_every_page_has_a_navigation_line_and_is_in_the_index(self):
        index = text_of(DOCS / "README.md")
        for page in PAGES:
            if page.name == "README.md":
                continue
            with self.subTest(page.name):
                self.assertRegex(text_of(page), r"\n# .+\n\n\[← Documentation index\]\(README\.md\) · ")
                self.assertIn(f"]({page.name})", index)

    def test_links_and_pictures_lead_somewhere(self):
        for page in WITH_HEADER:
            links = re.findall(r"\]\(([^)\s]+)\)", text_of(page)) + re.findall(
                r'src="([^"]+)"', text_of(page)
            )
            for link in links:
                if "://" in link:
                    continue
                name, _, anchor = link.partition("#")
                target = (page.parent / name).resolve() if name else page
                with self.subTest(page=page.name, link=link):
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(target))

    def test_every_address_of_the_api_is_described(self):
        reference = text_of(DOCS / "api-reference.md")
        controller = Controller(Display(SimulatedLink()))
        for name in (*controller.actions, "media", "saved"):
            with self.subTest(name):
                self.assertIn(f"\n| `{name}` |", reference)
        for route in create_app(controller).router.routes():
            path = route.resource.canonical
            if route.method == "GET" and path.startswith("/api/"):
                with self.subTest(path):
                    self.assertIn(f"`GET {path}`", reference)

    def test_changelog_knows_the_version_of_the_program(self):
        headings = re.findall(r"^## (.+)$", text_of(ROOT / "CHANGELOG.md"), flags=re.M)
        versions = [heading.split()[0] for heading in headings if heading != "Unreleased"]
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        self.assertEqual(versions[0], __version__)

    def test_every_system_value_is_described(self):
        guide = text_of(DOCS / "user-guide.md")
        for label in LABELS.values():
            with self.subTest(label):
                self.assertIn(f"`{label}`", guide)
