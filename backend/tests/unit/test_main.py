"""Program startup tests."""

from pathlib import Path
from typing import Any

import pytest

from aigameforge import main as main_module


def test_start_prints_link_and_uses_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[dict[str, Any]] = []
    logged_secrets: list[str] = []
    monkeypatch.setenv("AIGAMEFORGE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AIGAMEFORGE_FRONTEND_DIR", str(tmp_path / "missing"))
    monkeypatch.setenv("AIGAMEFORGE_PORT", "8123")
    monkeypatch.setattr("uvicorn.run", lambda _app, **kw: calls.append(kw))
    monkeypatch.setattr(
        main_module, "configure_logging", lambda _level, _path, s: logged_secrets.extend(s)
    )

    main_module.main()

    output = capsys.readouterr().out
    assert f"http://127.0.0.1:8123/#token={logged_secrets[0]}" in output
    assert "web page has not been built" in output
    assert (calls[0]["host"], calls[0]["port"]) == ("127.0.0.1", 8123)


def test_bad_settings_give_readable_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIGAMEFORGE_PORT", "1")
    with pytest.raises(SystemExit, match="AIGAMEFORGE_PORT"):
        main_module.main()
