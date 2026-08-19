"""The safety layer is the part that must never quietly stop working.

These use decoys shaped like the real thing — an executable wearing a .png
name, an SVG with a script tag, a zip that writes outside its directory — but
none of them are malware; they are the smallest files that exercise each check.
"""

import zipfile

import pytest

from agent_eyes import safety

MZ = b"MZ\x90\x00\x03\x00\x00\x00"
PNG = b"\x89PNG\r\n\x1a\n"


def write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return p


def test_real_png_passes(tmp_path):
    v = safety.inspect(write(tmp_path, "logo.png", PNG + b"pixels"))
    assert v.risk == "ok"
    assert v.detected_type == "image/png"
    assert not v.quarantined


def test_executable_disguised_as_image_is_caught_and_quarantined(tmp_path):
    v = safety.inspect(write(tmp_path, "logo.png", MZ + b"payload"))
    assert v.risk == "danger"
    assert v.quarantined
    assert v.path.name.endswith(".quarantined")
    assert not v.path.stat().st_mode & 0o111
    assert any("executable" in f for f in v.findings)


def test_mach_o_binary_is_executable(tmp_path):
    v = safety.inspect(write(tmp_path, "helper", b"\xcf\xfa\xed\xfe" + b"\x00" * 32))
    assert v.risk == "danger"


def test_svg_with_script_is_dangerous(tmp_path):
    evil = '<svg xmlns="http://www.w3.org/2000/svg"><script>fetch("http://x/")</script></svg>'
    v = safety.inspect(write(tmp_path, "icon.svg", evil))
    assert v.risk == "danger"
    assert any("SVG" in f for f in v.findings)


def test_svg_with_event_handler_is_dangerous(tmp_path):
    evil = '<svg xmlns="http://www.w3.org/2000/svg"><rect onload="alert(1)"/></svg>'
    assert safety.inspect(write(tmp_path, "i.svg", evil)).risk == "danger"


def test_plain_svg_passes(tmp_path):
    ok = '<svg xmlns="http://www.w3.org/2000/svg"><circle cx="5" cy="5" r="4"/></svg>'
    v = safety.inspect(write(tmp_path, "clean.svg", ok))
    assert v.risk == "ok"
    assert v.detected_type == "image/svg+xml"


def test_html_where_an_image_was_expected_is_caution_not_danger(tmp_path):
    """A block page wearing a .jpg name is an error, not an attack."""
    v = safety.inspect(write(tmp_path, "photo.jpg", "<!DOCTYPE html><html>Access denied</html>"))
    assert v.risk == "caution"
    assert not v.quarantined


def test_scripted_html_as_image_is_danger(tmp_path):
    v = safety.inspect(write(tmp_path, "photo.jpg", "<html><script>evil()</script></html>"))
    assert v.risk == "danger"


def test_zip_path_traversal_is_caught(tmp_path):
    z = tmp_path / "update.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../../etc/cron.d/pwn", "* * * * * root sh")
    v = safety.inspect(z)
    assert v.risk == "danger"
    assert any("escapes" in f for f in v.findings)


def test_office_macro_is_caught(tmp_path):
    z = tmp_path / "invoice.docx"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("word/vbaProject.bin", "\x00\x01")
        zf.writestr("[Content_Types].xml", "<Types/>")
    v = safety.inspect(z)
    assert v.risk == "danger"
    assert any("macro" in f.lower() for f in v.findings)


def test_ordinary_zip_passes(tmp_path):
    z = tmp_path / "assets.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("readme.txt", "hello")
    assert safety.inspect(z).risk == "ok"


def test_pdf_openaction_alone_is_not_flagged(tmp_path):
    """/OpenAction just sets the initial view; flagging it trains people to ignore us."""
    pdf = b"%PDF-1.4\n1 0 obj<</Type/Catalog/OpenAction[3 0 R /Fit]>>endobj\n"
    assert safety.inspect(write(tmp_path, "paper.pdf", pdf)).risk == "ok"


def test_pdf_with_javascript_is_flagged(tmp_path):
    pdf = b"%PDF-1.4\n1 0 obj<</OpenAction<</S/JavaScript/JS(app.alert(1))>>>>endobj\n"
    v = safety.inspect(write(tmp_path, "paper.pdf", pdf))
    assert v.risk == "caution"


def test_execute_bit_is_always_cleared(tmp_path):
    p = write(tmp_path, "photo.png", PNG + b"x")
    p.chmod(0o755)
    v = safety.inspect(p)
    assert not v.path.stat().st_mode & 0o111


def test_keep_dangerous_leaves_the_file_alone(tmp_path):
    p = write(tmp_path, "logo.png", MZ + b"payload")
    v = safety.inspect(p, isolate=False)
    assert v.risk == "danger"
    assert not v.quarantined
    assert p.exists()


def test_sha256_is_recorded(tmp_path):
    v = safety.inspect(write(tmp_path, "a.png", PNG))
    assert len(v.sha256) == 64


def test_empty_file_is_caution(tmp_path):
    assert safety.inspect(write(tmp_path, "empty.png", b"")).risk == "caution"


def test_docx_is_not_reported_as_a_type_mismatch(tmp_path):
    """A .docx really is a zip — that overlap is legitimate, not suspicious."""
    z = tmp_path / "notes.docx"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("word/document.xml", "<w/>")
    v = safety.inspect(z)
    assert not any("claims to be" in f for f in v.findings)


def test_scan_dir_reports_the_worst_risk(tmp_path):
    write(tmp_path, "good.png", PNG + b"x")
    write(tmp_path, "bad.png", MZ + b"x")
    report = safety.scan_dir(tmp_path)
    assert report["risk"] == "danger"
    assert report["checked"] == 2
    assert len(report["danger"]) == 1


@pytest.mark.parametrize("ext", ["exe", "dmg", "pkg", "scr", "ps1", "jar"])
def test_executable_extensions_are_never_safe(tmp_path, ext):
    v = safety.inspect(write(tmp_path, f"thing.{ext}", b"harmless text"))
    assert v.risk == "danger"
