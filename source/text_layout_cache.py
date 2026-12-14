"""Reuse page layout within a document revision when the user turns a page."""
import json


class TextLayoutCache:
    # Keep only the latest layout and limit the amount retained across requests.
    MAX_POINTS = 350_000
    MAX_LINES = 5_000

    def __init__(self):
        self.entry = None

    def layout(self, engine, font, text, settings, obstacles, humanize, realism):
        key = (
            text,
            settings,
            json.dumps((obstacles, humanize, realism), separators=(',', ':')),
        )
        owner = getattr(engine, 'layout_owner', engine)
        previous = self.entry
        if previous and previous[0] is owner and previous[1] is font and previous[2] == key:
            return previous[3:5]
        self.entry = None
        pages, lines = engine.layout_text_pages(
            text, *settings, obstacles, humanize, realism, return_lines=True
        )
        indexed_lines = {}
        for line in lines:
            indexed_lines.setdefault(line.get('page', 0), []).append(line)
        points = sum(len(stroke) for page in pages for stroke in page)
        if points <= self.MAX_POINTS and len(lines) <= self.MAX_LINES:
            self.entry = (owner, font, key, pages, indexed_lines)
        return pages, indexed_lines
