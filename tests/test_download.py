"""Naming and reporting behaviour of the downloader — no network required."""

from agent_eyes import download


def test_filename_from_url():
    assert download.filename_for("https://x.com/a/logo.png") == "logo.png"


def test_filename_prefers_content_disposition():
    name = download.filename_for("https://x.com/dl?id=9",
                                 disposition='attachment; filename="report card.pdf"')
    assert name == "report_card.pdf"


def test_extension_is_taken_from_content_type_when_the_url_has_none():
    assert download.filename_for("https://x.com/asset", "image/webp").endswith(".webp")


def test_path_separators_cannot_survive_a_filename():
    name = download.filename_for("https://x.com/../../etc/passwd")
    assert "/" not in name and ".." not in name


def test_unique_does_not_overwrite(tmp_path):
    (tmp_path / "a.png").write_bytes(b"x")
    assert download._unique(tmp_path / "a.png").name == "a-2.png"
