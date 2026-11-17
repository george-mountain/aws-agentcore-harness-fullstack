from app.public_text import PublicTextStream


def test_fragmented_thinking_never_reaches_output() -> None:
    emitted = []
    stream = PublicTextStream(emitted.append)
    for chunk in ['<thi', 'nking>private ', '<think>nested</think>', 'thought</thin', 'king>**Answer** &amp; ', '2 < 3']:
        stream.feed(chunk)
        assert 'private' not in ''.join(emitted)
    stream.close()
    assert ''.join(emitted) == '**Answer** &amp; 2 < 3'


def test_unclosed_thinking_is_not_flushed() -> None:
    emitted = []
    stream = PublicTextStream(emitted.append)
    stream.feed('Public answer. <thinking>private unfinished thought')
    stream.close()
    assert ''.join(emitted) == 'Public answer. '


def test_markdown_and_public_html_are_preserved() -> None:
    emitted = []
    stream = PublicTextStream(emitted.append)
    text = '## Title\n\n- **Bold**\n\n```html\n<div>Example</div><br/>\n```\n\n&#42;'
    stream.feed(text)
    stream.close()
    assert ''.join(emitted) == text
