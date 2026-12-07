import zipfile

from scripts.check_setup import MEMBER, check


def test_missing_zip_fails_with_clear_message(tmp_path):
    problems = check(tmp_path / "oma_master.sqlite.zip")
    assert len(problems) == 1 and "Missing" in problems[0] and "OMA-datasets" in problems[0]


def test_zip_without_database_fails(tmp_path):
    z = tmp_path / "oma_master.sqlite.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("other.txt", "x")
    assert "does not contain" in check(z)[0]


def test_broken_zip_fails(tmp_path):
    z = tmp_path / "oma_master.sqlite.zip"
    z.write_bytes(b"not a zip")
    assert "not a valid zip" in check(z)[0]


def test_valid_zip_passes(tmp_path):
    z = tmp_path / "oma_master.sqlite.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr(MEMBER, "")
    assert check(z) == []
