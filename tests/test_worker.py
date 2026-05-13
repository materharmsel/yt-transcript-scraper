from pathlib import Path
import worker


def test_read_queue_parses_tsv_rows(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    queue.write_text(
        "https://youtu.be/abc\td:/out\t0\n"
        "https://youtu.be/def\td:/out\t2\n",
        encoding="utf-8",
    )
    rows = worker.read_queue(queue)
    assert rows == [
        ("https://youtu.be/abc", "d:/out", 0),
        ("https://youtu.be/def", "d:/out", 2),
    ]


def test_read_queue_returns_empty_when_missing(tmp_path: Path):
    assert worker.read_queue(tmp_path / "missing.tsv") == []


def test_read_queue_skips_blank_lines(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    queue.write_text(
        "https://youtu.be/abc\td:/out\t0\n\n  \nhttps://youtu.be/def\td:/out\t1\n",
        encoding="utf-8",
    )
    assert len(worker.read_queue(queue)) == 2


def test_write_queue_roundtrip(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    rows = [
        ("https://youtu.be/abc", "d:/out", 0),
        ("https://youtu.be/def", "d:/out", 3),
    ]
    worker.write_queue(queue, rows)
    assert worker.read_queue(queue) == rows


def test_write_queue_is_atomic(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    worker.write_queue(queue, [("u", "d", 0)])
    assert not (tmp_path / "queue.tsv.tmp").exists()
