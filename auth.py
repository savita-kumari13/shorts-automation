import logging
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

from youtube_auth import SCOPES, client_secret_path, save_credentials


def configure_logging() -> None:
    """
    Configure basic logging for the auth script.

    Using logging instead of bare prints makes the output clearer and
    consistent with the rest of the automation system.
    """
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        )


def run_auth_flow() -> None:
    """
    Run the interactive OAuth flow locally and persist credentials.

    This script is **local-only** and is expected to open a browser window.
    It:
      - Resolves client_secret.json relative to this file (fixes cwd issues)
      - Performs OAuth login in the browser
      - Saves token.pickle (binary) and token.json (JSON) next to this file
      - Prints guidance for wiring credentials into CI / GitHub Actions
    """
    logger = logging.getLogger(__name__)

    try:
        secret_path = client_secret_path()
    except FileNotFoundError as exc:
        logger.error(
            "Cannot start OAuth flow because client_secret.json is missing: %s",
            exc,
        )
        sys.exit(1)

    logger.info("Starting OAuth flow using client secrets at %s", secret_path)

    flow = InstalledAppFlow.from_client_secrets_file(str(secret_path), SCOPES)

    # This opens a browser locally; it must never be used in headless CI.
    creds = flow.run_local_server(port=0)
    save_credentials(creds)

    logger.info("Authorization successful. token.pickle and token.json created.")
    logger.info(
        "To use these credentials in GitHub Actions, copy the contents of "
        "token.json into a repository secret (e.g. YOUTUBE_CREDENTIALS_JSON)."
    )


if __name__ == "__main__":
    configure_logging()
    run_auth_flow()
