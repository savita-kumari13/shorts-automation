import json
import logging
import os
import pickle
from pathlib import Path
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

logger = logging.getLogger(__name__)


def get_base_dir() -> Path:
    """
    Return the directory where this module lives.

    Using the module location instead of the current working directory
    makes the code robust to how/where it is invoked (local, CI, etc.).
    """
    return Path(__file__).resolve().parent


def get_path_relative(filename: str) -> Path:
    """Return an absolute path for a file in the project directory."""
    return get_base_dir() / filename


def client_secret_path() -> Path:
    """Return the path to client_secret.json and validate it exists."""
    path = get_path_relative("client_secret.json")
    if not path.is_file():
        raise FileNotFoundError(
            f"client_secret.json not found at expected path: {path}. "
            "Make sure the file is located next to auth.py/youtube_auth.py."
        )
    return path


def token_pickle_path() -> Path:
    """Return the path to the token.pickle file (may or may not exist)."""
    return get_path_relative("token.pickle")


def token_json_path() -> Path:
    """
    Path where we also store a JSON representation of the credentials.

    This makes it easy to copy the JSON into a GitHub Actions secret
    (e.g. YOUTUBE_CREDENTIALS_JSON) without handling binary data.
    """
    return get_path_relative("token.json")


def save_credentials(creds: Credentials) -> None:
    """
    Persist credentials to disk in both pickle and JSON formats.

    - token.pickle is used for local filesystem-based reuse.
    - token.json is a human readable version that can be copied into
      a GitHub Actions secret (YOUTUBE_CREDENTIALS_JSON).
    """
    pickle_path = token_pickle_path()
    json_path = token_json_path()

    pickle_path.parent.mkdir(parents=True, exist_ok=True)

    with pickle_path.open("wb") as f:
        pickle.dump(creds, f)
    logger.info("Saved credentials to %s", pickle_path)

    with json_path.open("w", encoding="utf-8") as f:
        f.write(creds.to_json())
    logger.info("Saved JSON credentials to %s (for use in CI secrets)", json_path)


def _load_credentials_from_env() -> Optional[Credentials]:
    """
    Load credentials from an environment variable if available.

    Expected:
        YOUTUBE_CREDENTIALS_JSON=<contents of token.json>
    """
    raw = os.environ.get("YOUTUBE_CREDENTIALS_JSON")
    if not raw:
        return None

    try:
        info = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.error(
            "Failed to parse YOUTUBE_CREDENTIALS_JSON as JSON: %s", exc, exc_info=True
        )
        raise

    creds = Credentials.from_authorized_user_info(info, SCOPES)
    logger.info("Loaded credentials from YOUTUBE_CREDENTIALS_JSON")
    return creds


def _load_credentials_from_pickle() -> Optional[Credentials]:
    """Load credentials from token.pickle on disk if it exists."""
    path = token_pickle_path()
    if not path.is_file():
        return None

    with path.open("rb") as f:
        creds = pickle.load(f)

    if not isinstance(creds, Credentials):
        raise TypeError(
            f"token.pickle at {path} does not contain valid Credentials object"
        )

    logger.info("Loaded credentials from %s", path)
    return creds


def _ensure_fresh_credentials(creds: Credentials, *, persist: bool) -> Credentials:
    """
    Refresh credentials if expired and a refresh_token is available.

    If `persist` is True, refreshed credentials are written back to disk.
    """
    if creds and creds.expired and creds.refresh_token:
        logger.info("Credentials expired; attempting refresh")
        creds.refresh(Request())
        logger.info("Credentials successfully refreshed")
        if persist:
            save_credentials(creds)
    return creds


def load_credentials_for_upload() -> Credentials:
    """
    Centralized entry point for non-interactive credential loading.

    Order of precedence:
    1. YOUTUBE_CREDENTIALS_JSON environment variable (CI-friendly)
    2. token.pickle in the project directory (local reuse)

    Raises RuntimeError with a clear message if no valid credentials
    can be loaded.
    """
    # Prefer environment-based credentials for CI / GitHub Actions.
    creds = _load_credentials_from_env()
    if creds is not None:
        # In a headless, ephemeral environment we usually skip persisting.
        return _ensure_fresh_credentials(creds, persist=False)

    # Fallback to local pickle file (primarily for local automation).
    creds = _load_credentials_from_pickle()
    if creds is not None:
        return _ensure_fresh_credentials(creds, persist=True)

    raise RuntimeError(
        "No YouTube credentials found. "
        "Set YOUTUBE_CREDENTIALS_JSON in the environment (recommended for CI), "
        "or run auth.py locally to generate token.pickle and token.json."
    )


__all__ = [
    "SCOPES",
    "get_base_dir",
    "get_path_relative",
    "client_secret_path",
    "token_pickle_path",
    "token_json_path",
    "save_credentials",
    "load_credentials_for_upload",
]

