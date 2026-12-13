from html.parser import HTMLParser
from pathlib import Path

from linkrot.model import Document, Link

# tag -> attribute that holds a link target
LINK_ATTRIBUTES = {"a": "href", "img": "src", "link": "href"}


class _LinkCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[Link] = []
        self.anchors: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        line = self.getpos()[0]

        link_attribute = LINK_ATTRIBUTES.get(tag)
        target = attributes.get(link_attribute) if link_attribute else None
        if target is not None and target.strip():
            self.links.append(Link(target.strip(), line))

        element_id = attributes.get("id")
        if element_id:
            self.anchors.add(element_id)
        # name= is an anchor only on <a>; on form fields it names a control.
        anchor_name = attributes.get("name") if tag == "a" else None
        if anchor_name:
            self.anchors.add(anchor_name)


def extract_html(path: Path, text: str) -> Document:
    collector = _LinkCollector()
    collector.feed(text)
    collector.close()
    return Document(path=path, links=collector.links, anchors=collector.anchors)
