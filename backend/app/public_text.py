from collections.abc import Callable
from html.parser import HTMLParser


class PublicTextStream(HTMLParser):
    """Suppress model thinking tags even when their delimiters span stream chunks."""

    def __init__(self, emit: Callable[[str], None]) -> None:
        super().__init__(convert_charrefs=False)
        self.emit = emit
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {'think', 'thinking'}:
            self.hidden += 1
        elif not self.hidden:
            self.emit(self.get_starttag_text())

    def handle_endtag(self, tag: str) -> None:
        if tag in {'think', 'thinking'}:
            self.hidden = max(0, self.hidden - 1)
        elif not self.hidden:
            self.emit(f'</{tag}>')

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.hidden and tag not in {'think', 'thinking'}:
            self.emit(self.get_starttag_text())

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.emit(data)

    def handle_entityref(self, name: str) -> None:
        self.handle_data(f'&{name};')

    def handle_charref(self, name: str) -> None:
        self.handle_data(f'&#{name};')

    def handle_comment(self, data: str) -> None:
        self.handle_data(f'<!--{data}-->')
