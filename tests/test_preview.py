"""``python -m bot.game preview``: one page that needs nothing else."""

import re
import shutil
from html.parser import HTMLParser

import pytest

from bot.game import load_pack
from bot.game.pack import GAMES_DIR, pack_path
from bot.game.preview import page
from bot.game.validate import validate

PACKS = [
    *sorted(p.name for p in GAMES_DIR.iterdir() if p.is_dir()),
    "tests/packs/reference",
]


class _Page(HTMLParser):
    VOID = {"meta", "line", "circle", "br", "hr"}

    def __init__(self, text):
        super().__init__()
        self.ids, self.links, self.open = [], [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.ids += [attrs["id"]] if "id" in attrs else []
        self.links += [attrs["href"]] if "href" in attrs else []
        assert not {"src", "srcset"} & attrs.keys()
        if tag not in self.VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        assert self.open.pop() == tag


@pytest.mark.parametrize("name", PACKS)
def test_page_is_complete_and_its_links_work(name):
    pack = load_pack(pack_path(name))
    text = page(pack, *validate(pack))
    parsed = _Page(text)
    assert not parsed.open
    assert len(set(parsed.ids)) == len(parsed.ids)
    inside = {link[1:] for link in parsed.links if link.startswith("#")}
    assert inside <= set(parsed.ids)
    assert not [li for li in parsed.links if li.startswith("/")]
    for province in pack.provinces:
        assert f">{province}</text>" in text
    assert "Built with the HKCU SDK" in text


def test_page_shows_problems_and_escapes_text(tmp_path):
    root = tmp_path / "game"
    shutil.copytree(GAMES_DIR / "norse", root)
    file = root / "map" / "provinces.csv"
    file.write_text(file.read_text().replace("Forest", "<b>Bog</b>", 1))
    pack = load_pack(root)
    text = page(pack, *validate(pack))
    assert "To fix" in text and "&lt;b&gt;Bog&lt;/b&gt;" in text
    assert not re.search(r"<b>Bog", text)
    assert "once the errors are fixed" in text
