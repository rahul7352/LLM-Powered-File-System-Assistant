import pytest

import fs_tools
from generate_samples import make_docx, make_pdf


@pytest.fixture(autouse=True)
def base(tmp_path):
    fs_tools.set_base_dir(tmp_path)
    (tmp_path / "resumes").mkdir()
    return tmp_path


@pytest.fixture
def sample(base):
    d = base / "resumes"
    (d / "a.txt").write_text("Alice\nExpert in Python and SQL.\nAlso knows python scripting.", encoding="utf-8")
    make_pdf(d / "b.pdf", ["Bob", "Java and Kafka developer"])
    make_docx(d / "c.docx", ["Carol", "React and TypeScript"])
    (d / "empty.txt").write_text("")
    (d / "bad.pdf").write_bytes(b"this is not a pdf")
    (d / "bad.docx").write_bytes(b"this is not a docx")
    (d / "notes.md").write_text("hi")
    return d


# ---- read_file ----
@pytest.mark.parametrize("name,expected", [("a.txt", "Python"), ("b.pdf", "Kafka"), ("c.docx", "TypeScript")])
def test_read_supported_formats(sample, name, expected):
    r = fs_tools.read_file(f"resumes/{name}")
    assert r["success"] and expected in r["content"]
    assert r["metadata"]["word_count"] > 0 and r["metadata"]["size_bytes"] > 0


def test_read_pdf_has_page_count(sample):
    assert fs_tools.read_file("resumes/b.pdf")["metadata"]["page_count"] == 1


def test_read_missing_file(sample):
    r = fs_tools.read_file("resumes/nope.txt")
    assert not r["success"] and "not found" in r["error"].lower()


def test_read_unsupported_type(sample):
    assert "Unsupported" in fs_tools.read_file("resumes/notes.md")["error"]


@pytest.mark.parametrize("name", ["bad.pdf", "bad.docx"])
def test_read_corrupt_files_do_not_raise(sample, name):
    r = fs_tools.read_file(f"resumes/{name}")
    assert not r["success"] and "Could not parse" in r["error"]


def test_read_empty_file_warns(sample):
    r = fs_tools.read_file("resumes/empty.txt")
    assert r["success"] and r["warnings"]


def test_read_directory_is_error(sample):
    assert not fs_tools.read_file("resumes")["success"]


def test_path_traversal_blocked(sample):
    assert "Access denied" in fs_tools.read_file("../../etc/passwd")["error"]
    assert not fs_tools.write_file("../evil.txt", "x")["success"]


# ---- list_files ----
def test_list_all(sample):
    names = [f["name"] for f in fs_tools.list_files("resumes")]
    assert names == sorted(names, key=str.lower) and "a.txt" in names and len(names) == 7


@pytest.mark.parametrize("ext", ["pdf", ".pdf", ".PDF"])
def test_list_filter_extension(sample, ext):
    names = [f["name"] for f in fs_tools.list_files("resumes", ext)]
    assert names == ["b.pdf", "bad.pdf"]


def test_list_metadata_fields(sample):
    item = fs_tools.list_files("resumes", "txt")[0]
    assert {"name", "size_bytes", "modified"} <= item.keys()


def test_list_missing_directory(base):
    out = fs_tools.list_files("missing")
    assert out[0]["success"] is False


# ---- write_file ----
def test_write_creates_directories(base):
    r = fs_tools.write_file("summaries/deep/x.txt", "héllo")
    assert r["success"] and r["bytes_written"] == len("héllo".encode())
    assert (base / "summaries/deep/x.txt").read_text(encoding="utf-8") == "héllo"


def test_write_overwrite_default_replaces(base):
    fs_tools.write_file("x.txt", "old")
    r = fs_tools.write_file("x.txt", "new")
    assert r["success"] and r["overwritten"] is True
    assert (base / "x.txt").read_text() == "new"


def test_write_overwrite_false_protects_existing_file(base):
    fs_tools.write_file("x.txt", "original")
    r = fs_tools.write_file("x.txt", "new", overwrite=False)
    assert not r["success"] and r["already_exists"] is True
    assert (base / "x.txt").read_text() == "original"


def test_write_overwrite_false_creates_new_file(base):
    r = fs_tools.write_file("new.txt", "hi", overwrite=False)
    assert r["success"] and r["overwritten"] is False


def test_write_rejects_non_string(base):
    assert not fs_tools.write_file("x.txt", 123)["success"]


def test_write_to_directory_fails(sample):
    assert not fs_tools.write_file("resumes", "x")["success"]


# ---- search_in_file ----
def test_search_case_insensitive_with_context(sample):
    r = fs_tools.search_in_file("resumes/a.txt", "PYTHON")
    assert r["success"] and r["match_count"] == 2
    assert all("ython" in m["context"] for m in r["matches"])
    assert r["matches"][0]["line"] == 2


def test_search_no_match(sample):
    assert fs_tools.search_in_file("resumes/a.txt", "golang")["match_count"] == 0


def test_search_empty_keyword(sample):
    assert not fs_tools.search_in_file("resumes/a.txt", "  ")["success"]


def test_search_special_characters_are_literal(sample):
    assert fs_tools.search_in_file("resumes/a.txt", "C++(")["match_count"] == 0


def test_search_propagates_read_errors(sample):
    assert not fs_tools.search_in_file("resumes/nope.txt", "x")["success"]
