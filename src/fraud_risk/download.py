"""Download the ULB credit-card CSV from Kaggle into data/.

Kaggle requires an account. Credentials come from the environment
(``KAGGLE_API_TOKEN``, or ``KAGGLE_USERNAME`` and ``KAGGLE_KEY``) or from
``~/.kaggle/kaggle.json``. They are never written to the repository and never
included in error messages.

If the download cannot run, place ``creditcard.csv`` at ``data/creditcard.csv``
yourself. The loader does not care which of the two ways produced the file.
"""

import argparse
import base64
import json
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from fraud_risk.dataset import DEFAULT_DATASET_PATH

KAGGLE_DATASET = "mlg-ulb/creditcardfraud"
DOWNLOAD_URL = f"https://www.kaggle.com/api/v1/datasets/download/{KAGGLE_DATASET}"
CSV_NAME = "creditcard.csv"
USER_AGENT = "fraud-risk-platform/0.1 (educational dataset download)"


class MissingKaggleCredentials(RuntimeError):
    """No Kaggle token was available. The CSV can still be placed by hand."""


class DatasetDownloadError(RuntimeError):
    """Kaggle was contacted and did not return the dataset zip."""


@dataclass(frozen=True)
class KaggleAuth:
    """Credentials for one download attempt.

    ``token`` and ``key`` are omitted from ``repr`` so a log of this object
    cannot leak them.
    """

    token: str | None = field(default=None, repr=False)
    username: str | None = None
    key: str | None = field(default=None, repr=False)


def resolve_kaggle_auth(
    environ: Mapping[str, str] | None = None,
    *,
    kaggle_json: Path | None = None,
) -> KaggleAuth:
    """Read Kaggle credentials from the environment, then from kaggle.json.

    A token wins over the username/key pair. Pass ``environ`` to use that
    mapping instead of ``os.environ``. Pass ``kaggle_json`` to use a path
    other than ``~/.kaggle/kaggle.json``. Tests pass both, so they do not
    read a real token.
    """
    env = environ if environ is not None else _os_environ()
    token = env.get("KAGGLE_API_TOKEN", "").strip()
    if token:
        return KaggleAuth(token=token)
    username = env.get("KAGGLE_USERNAME", "").strip()
    key = env.get("KAGGLE_KEY", "").strip()
    if username and key:
        return KaggleAuth(username=username, key=key)
    path = Path.home() / ".kaggle" / "kaggle.json" if kaggle_json is None else kaggle_json
    if path.is_file():
        return _auth_from_json(path)
    raise MissingKaggleCredentials(_missing_credentials_message())


def build_download_request(auth: KaggleAuth) -> urllib.request.Request:
    """Build the Kaggle dataset request. Does not send it."""
    if auth.token:
        authorization = f"Bearer {auth.token}"
    elif auth.username and auth.key:
        raw = f"{auth.username}:{auth.key}".encode()
        authorization = "Basic " + base64.b64encode(raw).decode("ascii")
    else:
        raise MissingKaggleCredentials(_missing_credentials_message())
    return urllib.request.Request(
        DOWNLOAD_URL,
        headers={"Authorization": authorization, "User-Agent": USER_AGENT},
        method="GET",
    )


def describe_http_error(status: int) -> str:
    """Explain a failed download without quoting the response body.

    The body is omitted on purpose. A redirect or an error page can carry a
    signed URL, and the status code is enough to tell a bad token from an
    outage.
    """
    manual = f"You can place {CSV_NAME} at {DEFAULT_DATASET_PATH.as_posix()} instead."
    if status in (401, 403):
        return (
            f"Kaggle rejected the download (HTTP {status}). "
            "Check KAGGLE_API_TOKEN, or KAGGLE_USERNAME and KAGGLE_KEY. "
            "The secret is not included in this message. " + manual
        )
    return f"Kaggle download failed with HTTP {status}. " + manual


def download_to_file(request: urllib.request.Request, dest: Path, *, timeout: int = 180) -> None:
    """Stream ``request`` to ``dest``. A partial file is removed on failure.

    The bytes land in ``dest`` + ``.part`` and are renamed only after the
    response is fully read, so an interrupted download is not mistaken for a
    finished file.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".part")
    try:
        with (
            urllib.request.urlopen(request, timeout=timeout) as response,
            partial.open("wb") as handle,
        ):
            shutil.copyfileobj(response, handle, length=1024 * 1024)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    partial.replace(dest)


def extract_creditcard_csv(zip_path: Path, dest: Path) -> None:
    """Pull the single ``creditcard.csv`` member out of the Kaggle zip.

    Members with an absolute path or a ``..`` segment are refused. The CSV is
    written to a ``.part`` file and renamed when the copy finishes.
    """
    try:
        archive = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as exc:
        raise ValueError(
            "Kaggle did not return a zip containing creditcard.csv. "
            "The download was discarded. "
            f"Place the CSV at {DEFAULT_DATASET_PATH.as_posix()} manually."
        ) from exc
    with archive:
        chosen: zipfile.ZipInfo | None = None
        for info in archive.infolist():
            if info.is_dir():
                continue
            member = Path(info.filename)
            if member.is_absolute() or ".." in member.parts:
                raise ValueError(f"refusing unsafe zip member {info.filename!r}")
            if member.name != CSV_NAME:
                continue
            if chosen is not None:
                raise ValueError("the zip contains more than one creditcard.csv")
            chosen = info
        if chosen is None:
            raise ValueError("the zip does not contain creditcard.csv")
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_name(dest.name + ".part")
        try:
            with archive.open(chosen) as source, partial.open("wb") as handle:
                shutil.copyfileobj(source, handle, length=1024 * 1024)
        except Exception:
            partial.unlink(missing_ok=True)
            raise
        partial.replace(dest)


def download_creditcard(
    dest: Path,
    *,
    force: bool = False,
    environ: Mapping[str, str] | None = None,
    kaggle_json: Path | None = None,
) -> str:
    """Download the CSV if it is missing.

    Returns ``"present"`` when ``dest`` already exists and ``force`` is false,
    including when no Kaggle credentials are configured. Returns
    ``"downloaded"`` after a successful download.
    """
    dest = Path(dest)
    if dest.is_file() and not force:
        return "present"
    auth = resolve_kaggle_auth(environ, kaggle_json=kaggle_json)
    request = build_download_request(auth)
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "creditcard.zip"
        try:
            download_to_file(request, zip_path)
        except urllib.error.HTTPError as exc:
            raise DatasetDownloadError(describe_http_error(exc.code)) from exc
        except urllib.error.URLError as exc:
            raise DatasetDownloadError(
                "Could not reach Kaggle. "
                f"Place {CSV_NAME} at {DEFAULT_DATASET_PATH.as_posix()}. "
                f"Network error: {exc.reason}"
            ) from exc
        extract_creditcard_csv(zip_path, dest)
    return "downloaded"


def main(argv: list[str] | None = None) -> None:
    """Download creditcard.csv, or leave an existing file in place."""
    parser = argparse.ArgumentParser(
        description=(
            "Download the ULB credit-card fraud CSV from Kaggle into data/. "
            "Credentials are read from the environment or ~/.kaggle/kaggle.json "
            "and are not stored in the repo."
        )
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=DEFAULT_DATASET_PATH,
        help=f"Where to write the CSV (default: {DEFAULT_DATASET_PATH.as_posix()})",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Download again even if the destination file already exists.",
    )
    args = parser.parse_args(argv)
    try:
        status = download_creditcard(args.dest, force=args.force)
    except MissingKaggleCredentials as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from exc
    except (DatasetDownloadError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from exc
    if status == "present":
        print(f"Already present, left unchanged: {args.dest}")
    else:
        print(f"Downloaded {CSV_NAME} to {args.dest}")


def _os_environ() -> Mapping[str, str]:
    return os.environ


def _auth_from_json(path: Path) -> KaggleAuth:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MissingKaggleCredentials(
            f"Could not read {path}. Set KAGGLE_API_TOKEN, or KAGGLE_USERNAME and KAGGLE_KEY."
        ) from exc
    username = str(payload.get("username", "")).strip()
    key = str(payload.get("key", "")).strip()
    if not username or not key:
        raise MissingKaggleCredentials(
            f"{path} must contain username and key. Or set KAGGLE_API_TOKEN in the environment."
        )
    return KaggleAuth(username=username, key=key)


def _missing_credentials_message() -> str:
    return (
        "No Kaggle credentials found. Set KAGGLE_API_TOKEN, or both "
        "KAGGLE_USERNAME and KAGGLE_KEY, or place kaggle.json in ~/.kaggle/. "
        f"Alternatively, download {CSV_NAME} from "
        "https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud "
        f"and save it at {DEFAULT_DATASET_PATH.as_posix()}. "
        "Do not commit the file or the credentials."
    )


if __name__ == "__main__":
    main()
