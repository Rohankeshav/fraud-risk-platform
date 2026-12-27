"""Dataset download without calling Kaggle."""

import base64
import json
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

from fraud_risk.download import (
    CSV_NAME,
    DatasetDownloadError,
    MissingKaggleCredentials,
    build_download_request,
    describe_http_error,
    download_creditcard,
    download_to_file,
    extract_creditcard_csv,
    main,
    resolve_kaggle_auth,
)


def test_token_beats_username_and_key() -> None:
    auth = resolve_kaggle_auth(
        {"KAGGLE_API_TOKEN": " token ", "KAGGLE_USERNAME": "user", "KAGGLE_KEY": "key"},
        kaggle_json=Path("/does/not/exist.json"),
    )
    assert auth.token == "token"
    assert auth.username is None


def test_username_and_key_are_used_when_there_is_no_token(tmp_path: Path) -> None:
    auth = resolve_kaggle_auth(
        {"KAGGLE_USERNAME": "user", "KAGGLE_KEY": "key"},
        kaggle_json=tmp_path / "missing.json",
    )
    request = build_download_request(auth)
    expected = "Basic " + base64.b64encode(b"user:key").decode("ascii")
    assert request.get_header("Authorization") == expected
    assert request.get_full_url().endswith("mlg-ulb/creditcardfraud")
    assert "key" not in request.get_full_url()


def test_kaggle_json_is_the_fallback(tmp_path: Path) -> None:
    path = tmp_path / "kaggle.json"
    path.write_text(json.dumps({"username": "from-file", "key": "file-key"}), encoding="utf-8")
    auth = resolve_kaggle_auth({}, kaggle_json=path)
    assert auth.username == "from-file"
    assert auth.key == "file-key"
    assert "file-key" not in repr(auth)


def test_missing_credentials_do_not_invent_a_token(tmp_path: Path) -> None:
    with pytest.raises(MissingKaggleCredentials, match="Do not commit"):
        resolve_kaggle_auth({}, kaggle_json=tmp_path / "nope.json")


def test_broken_kaggle_json_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "kaggle.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(MissingKaggleCredentials, match="Could not read"):
        resolve_kaggle_auth({}, kaggle_json=path)


def test_http_error_text_has_no_response_body() -> None:
    message = describe_http_error(401)
    assert "HTTP 401" in message
    assert "data/creditcard.csv" in message
    assert "signed" not in message


def test_extracts_the_single_csv_member(tmp_path: Path) -> None:
    archive_path = tmp_path / "dataset.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("readme.txt", "ignore me")
        archive.writestr(CSV_NAME, "Time,Amount,Class\n0,1,0\n")
    dest = tmp_path / "out" / CSV_NAME
    extract_creditcard_csv(archive_path, dest)
    assert dest.read_text(encoding="utf-8").startswith("Time,Amount,Class")
    assert not dest.with_name(dest.name + ".part").exists()


def test_rejects_unsafe_duplicate_or_missing_members(tmp_path: Path) -> None:
    slip = tmp_path / "slip.zip"
    with zipfile.ZipFile(slip, "w") as archive:
        archive.writestr("../creditcard.csv", "nope")
    with pytest.raises(ValueError, match="unsafe"):
        extract_creditcard_csv(slip, tmp_path / CSV_NAME)

    duplicate = tmp_path / "two.zip"
    with zipfile.ZipFile(duplicate, "w") as archive:
        archive.writestr(CSV_NAME, "a")
        archive.writestr(f"nested/{CSV_NAME}", "b")
    with pytest.raises(ValueError, match="more than one"):
        extract_creditcard_csv(duplicate, tmp_path / CSV_NAME)

    empty = tmp_path / "empty.zip"
    with zipfile.ZipFile(empty, "w") as archive:
        archive.writestr("other.csv", "a")
    with pytest.raises(ValueError, match="does not contain"):
        extract_creditcard_csv(empty, tmp_path / CSV_NAME)

    not_a_zip = tmp_path / "not.zip"
    not_a_zip.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="not return a zip"):
        extract_creditcard_csv(not_a_zip, tmp_path / CSV_NAME)


def test_existing_csv_is_left_alone_without_credentials(tmp_path: Path) -> None:
    dest = tmp_path / CSV_NAME
    dest.write_text("already here", encoding="utf-8")
    status = download_creditcard(dest, environ={}, kaggle_json=tmp_path / "missing.json")
    assert status == "present"
    assert dest.read_text(encoding="utf-8") == "already here"


def test_force_without_credentials_does_not_replace_the_file(tmp_path: Path) -> None:
    dest = tmp_path / CSV_NAME
    dest.write_text("keep me", encoding="utf-8")
    with pytest.raises(MissingKaggleCredentials):
        download_creditcard(
            dest,
            force=True,
            environ={},
            kaggle_json=tmp_path / "missing.json",
        )
    assert dest.read_text(encoding="utf-8") == "keep me"


def test_failed_read_removes_the_partial_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class BrokenResponse:
        def read(self, _size: int = -1) -> bytes:
            raise urllib.error.URLError("connection dropped")

        def __enter__(self) -> "BrokenResponse":
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda *_args, **_kwargs: BrokenResponse())
    dest = tmp_path / "creditcard.zip"
    with pytest.raises(urllib.error.URLError):
        download_to_file(urllib.request.Request("https://example.invalid/data"), dest)
    assert not dest.exists()
    assert not dest.with_name(dest.name + ".part").exists()


def test_download_maps_http_401_to_a_credential_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_unauthorized(*_args: object, **_kwargs: object) -> None:
        raise urllib.error.HTTPError(
            "https://www.kaggle.com/api/v1/datasets/download/mlg-ulb/creditcardfraud",
            401,
            "Unauthorized",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )

    monkeypatch.setattr("fraud_risk.download.download_to_file", raise_unauthorized)
    with pytest.raises(DatasetDownloadError, match="HTTP 401") as caught:
        download_creditcard(
            tmp_path / CSV_NAME,
            environ={"KAGGLE_API_TOKEN": "super-secret-token"},
            kaggle_json=tmp_path / "missing.json",
        )
    assert "super-secret-token" not in str(caught.value)


def test_cli_missing_credentials_exits_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("KAGGLE_API_TOKEN", raising=False)
    monkeypatch.delenv("KAGGLE_USERNAME", raising=False)
    monkeypatch.delenv("KAGGLE_KEY", raising=False)
    dest = tmp_path / "out" / CSV_NAME
    with pytest.raises(SystemExit) as caught:
        main(["--dest", str(dest)])
    assert caught.value.code == 2
    assert not dest.exists()
    assert "KAGGLE_API_TOKEN" in capsys.readouterr().err


def test_cli_reports_an_existing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dest = tmp_path / CSV_NAME
    dest.write_text("x", encoding="utf-8")
    main(["--dest", str(dest)])
    assert "Already present" in capsys.readouterr().out
