from ml2discord.discord import chunk_text


def test_chunk_text_respects_limit() -> None:
    text = "Paragraph one.\n\n" + ("word " * 700)
    chunks = chunk_text(text, 400)

    assert chunks
    assert all(len(chunk) <= 400 for chunk in chunks)
    assert "Paragraph one." in chunks[0]


def test_chunk_text_handles_empty_text() -> None:
    assert chunk_text("   ", 2000) == []


def test_chunk_text_keeps_last_split_piece_open_for_next_paragraph() -> None:
    long_paragraph = "a" * 12
    trailing_paragraph = "bbb"

    chunks = chunk_text(f"{long_paragraph}\n\n{trailing_paragraph}", 10)

    assert chunks == ["aaaaaaaaaa", "aa\n\nbbb"]
