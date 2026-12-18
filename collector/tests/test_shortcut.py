from pathlib import Path

from douyin_collector import shortcut


def test_script_quotes_paths(tmp_path):
    s = shortcut.powershell_script(Path("C:/a'b/run.bat"), Path("C:/a'b"), None)
    assert "'C:/a''b/run.bat'" in s and "도우인 수집기" in s and "IconLocation" not in s


def test_icon_is_valid_ico(tmp_path):
    data = shortcut.make_icon(tmp_path / "i.ico").read_bytes()
    assert data[:4] == b"\x00\x00\x01\x00" and data[22:26] == b"\x89PNG"


def test_non_windows_does_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(shortcut.sys, "platform", "linux")
    assert shortcut.create(tmp_path, log=lambda *_: None) is None
    assert not (tmp_path / ".shortcut_made").exists()


def test_package_icon_installed_and_refreshed(tmp_path):
    dest = shortcut.install_icon(tmp_path)
    data = dest.read_bytes()
    assert data == shortcut.PACKAGE_ICON.read_bytes() and data[:4] == b"\x00\x00\x01\x00"
    dest.write_bytes(b"old")
    assert shortcut.install_icon(tmp_path).read_bytes() == data
