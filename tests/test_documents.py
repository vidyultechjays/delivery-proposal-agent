from pathlib import Path

import pytest

from discovery.documents import BundleError, load_bundle

FIXTURE = Path(__file__).parent / "fixtures" / "bundle_basic"


def _bundle(tmp_path, files: dict[str, bytes]):
    (tmp_path / "docs").mkdir()
    for name, data in files.items():
        (tmp_path / "docs" / name).write_bytes(data)
    return tmp_path


def test_loads_md_and_txt_with_ids():
    b = load_bundle(FIXTURE)
    assert set(b.docs) == {"01-notes", "02-email"}
    assert b.docs["02-email"].doc_type == "email"
    assert b.docs["02-email"].date == "2026-11-20"
    assert b.docs["01-notes"].doc_type == "other"


def test_read_lines_numbers_and_clamps():
    b = load_bundle(FIXTURE)
    out = b.read_lines("01-notes", 0, 999)
    assert out.startswith("1: ")
    assert len(out.splitlines()) == len(b.docs["01-notes"].lines)


def test_read_lines_unknown_doc_raises():
    with pytest.raises(KeyError):
        load_bundle(FIXTURE).read_lines("nope", 1, 2)


def test_line_is_one_indexed():
    d = load_bundle(FIXTURE).docs["01-notes"]
    assert d.line(1).startswith("# Discovery call notes")


def test_empty_bundle_raises(tmp_path):
    (tmp_path / "docs").mkdir()
    with pytest.raises(BundleError, match="no supported documents"):
        load_bundle(tmp_path)


def test_empty_file_skipped_with_warning(tmp_path):
    b = load_bundle(_bundle(tmp_path, {"a.md": b"hello\n", "empty.md": b""}))
    assert "empty" not in b.docs
    assert any("empty.md" in w for w in b.warnings)


def test_non_utf8_replaced_with_warning(tmp_path):
    b = load_bundle(_bundle(tmp_path, {"bad.txt": b"\xff\xfeabc\n"}))
    assert "bad" in b.docs
    assert any("bad.txt" in w for w in b.warnings)


def test_unsupported_extension_ignored_with_warning(tmp_path):
    b = load_bundle(_bundle(tmp_path, {"a.md": b"hi\n", "deck.pdf": b"%PDF"}))
    assert "deck" not in b.docs
    assert any("deck.pdf" in w for w in b.warnings)
