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


def test_package_icon_installed_with_versioned_name(tmp_path):
    (tmp_path / "douyin_collector.ico").write_bytes(b"old")
    (tmp_path / "icon_deadbeef.ico").write_bytes(b"old")
    dest = shortcut.install_icon(tmp_path)
    assert dest.name.startswith("icon_") and dest.read_bytes() == shortcut.PACKAGE_ICON.read_bytes()
    assert sorted(p.name for p in tmp_path.iterdir()) == [dest.name]  # 옛 아이콘 파일 정리
    assert shortcut.install_icon(tmp_path) == dest


def test_script_refreshes_icon_cache():
    s = shortcut.powershell_script(shortcut.COLLECTOR_DIR / "run.bat", shortcut.COLLECTOR_DIR, None)
    assert "ie4uinit.exe" in s and "-show" in s and s.startswith("$ErrorActionPreference")
