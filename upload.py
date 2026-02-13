import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from youtube_auth import get_path_relative, load_credentials_for_upload


def configure_logging() -> None:
    """
    Configure basic logging for the upload script.

    Logging is preferred over print statements for production automation.
    """
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        )


logger = logging.getLogger(__name__)


def _require_env(name: str) -> str:
    """Fetch a required environment variable or exit with a clear message."""
    value = os.environ.get(name)
    if not value:
        logger.error(
            "Missing required environment variable %s. "
            "Set it before running upload.py.",
            name,
        )
        sys.exit(1)
    return value


def _optional_env_list(name: str) -> Optional[List[str]]:
    """Parse a comma-separated environment variable into a list of strings."""
    raw = os.environ.get(name)
    if not raw:
        return None
    return [item.strip() for item in raw.split(",") if item.strip()]


def _parse_publish_at_utc(value: str) -> str:
    """
    Parse a time string and return an RFC3339 UTC string for YouTube.

    Accepted inputs:
      - 2026-02-14T15:00:00Z
      - 2026-02-14T15:00:00 (assumed UTC)
      - 2026-02-14T15:00:00+02:00 (will be converted to UTC)
    """
    try:
        if value.endswith("Z"):
            dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc
            )
        else:
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
    except Exception:
        logger.error(
            "Invalid YOUTUBE_PUBLISH_AT value: %s. "
            "Expected an ISO 8601 datetime string, e.g. 2026-02-14T15:00:00Z",
            value,
        )
        sys.exit(1)

    # YouTube expects RFC3339, which is compatible with ISO 8601 using 'Z'.
    return dt.isoformat().replace("+00:00", "Z")


def _resolve_video_path() -> Path:
    """
    Resolve the video path relative to the script directory.

    YOUTUBE_VIDEO_PATH (optional): overrides the default video filename.
    If unset, defaults to 'video.mp4' next to this file.
    """
    override = os.environ.get("YOUTUBE_VIDEO_PATH")
    filename = override if override else "video.mp4"
    path = get_path_relative(filename)

    if not path.is_file():
        logger.error(
            "Video file not found at %s. "
            "Ensure the file exists relative to the project directory or set "
            "YOUTUBE_VIDEO_PATH.",
            path,
        )
        sys.exit(1)

    return path


def build_youtube_client():
    """
    Build an authorized YouTube Data API client using stored credentials.

    This function must NOT trigger any browser-based OAuth flow to remain
    compatible with headless environments (e.g. GitHub Actions).
    """
    creds = load_credentials_for_upload()
    return build("youtube", "v3", credentials=creds)


def upload_video() -> None:
    """
    Upload a video as a YouTube Short and schedule its publish time.

    Configuration is provided via environment variables:
      - YOUTUBE_TITLE (required)
      - YOUTUBE_DESCRIPTION (optional, default empty)
      - YOUTUBE_TAGS (optional, comma-separated)
      - YOUTUBE_PUBLISH_AT (required, ISO 8601 / RFC3339-like, in UTC)
      - YOUTUBE_VIDEO_PATH (optional, defaults to video.mp4)
    """
    title = _require_env("YOUTUBE_TITLE")
    description = os.environ.get("YOUTUBE_DESCRIPTION", "")
    tags = _optional_env_list("YOUTUBE_TAGS")
    publish_at_raw = _require_env("YOUTUBE_PUBLISH_AT")
    publish_at = _parse_publish_at_utc(publish_at_raw)

    video_path = _resolve_video_path()

    logger.info("Preparing upload for video at %s", video_path)

    youtube = build_youtube_client()

    body = {
        "snippet": {
            "title": title,
            "description": description,
        },
        "status": {
            # For scheduled publish, video starts as private until publishAt.
            "privacyStatus": "private",
            "publishAt": publish_at,
            "selfDeclaredMadeForKids": False,
        },
    }

    if tags:
        body["snippet"]["tags"] = tags

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True)

    try:
        request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )

        logger.info("Starting video upload to YouTube...")
        response = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                logger.info("Upload progress: %.2f%%", float(status.progress()) * 100)

        video_id = response.get("id")
        if not video_id:
            logger.error("Upload completed but no video ID was returned.")
            sys.exit(1)

        # Per spec: print video id and exit cleanly.
        print(video_id)
        logger.info("Upload successful. Video ID: %s", video_id)

    except HttpError as exc:
        logger.error("YouTube API error: %s", exc, exc_info=True)
        sys.exit(1)
    except Exception as exc:  # pragma: no cover - defensive
        logger.error("Unexpected error during upload: %s", exc, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    configure_logging()
    upload_video()
