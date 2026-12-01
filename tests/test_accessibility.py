"""Static WCAG checks on the dashboard markup (labels, landmarks, headings, tables, dialog)."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

INDEX = Path(__file__).resolve().parent.parent / "static" / "index.html"
VOID = {"meta", "link", "input", "br", "img", "hr", "source"}


class Node:
    """A minimal DOM element: tag, attributes, children and direct text."""

    def __init__(self, tag: str, attrs: dict[str, str], parent: Node | None) -> None:
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children: list[Node] = []
        self.text = ""

    def ancestors(self) -> list[Node]:
        """Parents up to the document root, nearest first."""
        node, out = self.parent, []
        while node:
            out.append(node)
            node = node.parent
        return out

    def all_text(self) -> str:
        """Text of this element and all descendants."""
        return (self.text + "".join(c.all_text() for c in self.children)).strip()


class TreeBuilder(HTMLParser):
    """Builds a Node tree from HTML (void elements never take children)."""

    def __init__(self) -> None:
        super().__init__()
        self.root = Node("#root", {}, None)
        self.current = self.root
        self.nodes: list[Node] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Open an element (void elements close immediately)."""
        node = Node(tag, {k: v or "" for k, v in attrs}, self.current)
        self.current.children.append(node)
        self.nodes.append(node)
        if tag not in VOID:
            self.current = node

    def handle_endtag(self, tag: str) -> None:
        """Close the nearest open element with this tag."""
        node = self.current
        while node.parent and node.tag != tag:
            node = node.parent
        if node.parent:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        """Append text to the current element."""
        self.current.text += data


@pytest.fixture(name="dom", scope="module")
def fixture_dom() -> TreeBuilder:
    """Parsed dashboard markup, shared by all checks in this module."""
    builder = TreeBuilder()
    builder.feed(INDEX.read_text(encoding="utf-8"))
    return builder


def find(dom: TreeBuilder, tag: str) -> list[Node]:
    """All elements with this tag."""
    return [n for n in dom.nodes if n.tag == tag]


def ids(dom: TreeBuilder) -> set[str]:
    """Every id defined in the document."""
    return {n.attrs["id"] for n in dom.nodes if "id" in n.attrs}


def test_document_language_title_and_viewport(dom):
    """Document language title and viewport."""
    (html,) = find(dom, "html")
    assert html.attrs.get("lang") == "en"
    assert find(dom, "title")[0].all_text()
    assert any(m.attrs.get("name") == "viewport" for m in find(dom, "meta"))


def test_landmarks_and_skip_link(dom):
    """Landmarks and skip link."""
    for tag in ("header", "nav", "main", "footer"):
        assert find(dom, tag), f"missing <{tag}> landmark"
    skip = next(a for a in find(dom, "a") if "skip-link" in a.attrs.get("class", ""))
    assert skip.attrs["href"].lstrip("#") in ids(dom)


def test_single_h1_and_no_skipped_heading_levels(dom):
    """Single h1 and no skipped heading levels."""
    levels = [int(n.tag[1]) for n in dom.nodes if re.fullmatch(r"h[1-6]", n.tag)]
    assert levels.count(1) == 1 and levels[0] == 1
    for previous, current in zip(levels, levels[1:], strict=False):
        assert current <= previous + 1, f"heading jumps from h{previous} to h{current}"


def test_every_form_control_has_a_label(dom):
    """Every form control has a label."""
    labelled_by_for = {n.attrs.get("for") for n in find(dom, "label")}
    for control in [*find(dom, "input"), *find(dom, "select"), *find(dom, "textarea")]:
        wrapped = any(a.tag == "label" for a in control.ancestors())
        has_for = control.attrs.get("id") in labelled_by_for
        assert wrapped or has_for or control.attrs.get("aria-label"), (
            f"unlabelled control: {control.attrs}"
        )


def test_buttons_and_links_have_accessible_names(dom):
    """Buttons and links have accessible names."""
    for node in [*find(dom, "button"), *find(dom, "a")]:
        name = node.all_text() or node.attrs.get("aria-label") or node.attrs.get("data-i18n")
        assert name, f"<{node.tag}> without an accessible name: {node.attrs}"
    assert all(b.attrs.get("type") for b in find(dom, "button")), "buttons need an explicit type"


def test_tables_have_captions_and_scoped_headers(dom):
    """Tables have captions and scoped headers."""
    tables = find(dom, "table")
    assert tables
    for table in tables:
        assert any(c.tag == "caption" for c in table.children), "table without caption"
    for th in find(dom, "th"):
        assert th.attrs.get("scope") in {"col", "row"}


def test_aria_references_resolve(dom):
    """Aria references resolve."""
    known = ids(dom)
    for node in dom.nodes:
        for attr in ("aria-labelledby", "aria-describedby", "for"):
            for ref in node.attrs.get(attr, "").split():
                assert ref in known, f"{attr}={ref!r} points to a missing id"


def test_live_region_dialog_and_language_toggle(dom):
    """Live region dialog and language toggle."""
    assert any(
        n.attrs.get("role") == "status" and n.attrs.get("aria-live") == "polite" for n in dom.nodes
    )
    (dialog,) = find(dom, "dialog")
    assert dialog.attrs.get("aria-labelledby") in ids(dom)
    toggle = next(n for n in dom.nodes if n.attrs.get("id") == "lang-toggle")
    assert (
        toggle.attrs.get("aria-pressed") in {"true", "false"} and toggle.attrs.get("lang") == "hi"
    )


def test_no_inline_scripts_or_styles(dom):
    """Strict CSP compatibility: all script and style come from files."""
    for script in find(dom, "script"):
        assert script.attrs.get("src") and not script.all_text()
    assert not find(dom, "style")
    assert not any("style" in n.attrs for n in dom.nodes)
    assert not any(k.startswith("on") for n in dom.nodes for k in n.attrs)


def test_css_supports_focus_reduced_motion_and_dark_mode():
    """Css supports focus reduced motion and dark mode."""
    css = (INDEX.parent / "styles.css").read_text(encoding="utf-8")
    assert ":focus-visible" in css
    assert "prefers-reduced-motion" in css
    assert "prefers-color-scheme: dark" in css
