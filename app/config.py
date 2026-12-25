import os

# Local development only: matches the credentials and port in docker-compose.yml.
DEV_DATABASE_URL = (
    "postgresql+psycopg://walletledger:walletledger@127.0.0.1:5435/walletledger"
)

DATABASE_URL = os.environ.get("DATABASE_URL", DEV_DATABASE_URL)

# For measurements only: with WALLETLEDGER_SINGLE_EXTERNAL=1, every deposit comes
# from the first external account instead of a random one of all ten.
SINGLE_EXTERNAL_ACCOUNT = os.environ.get("WALLETLEDGER_SINGLE_EXTERNAL") == "1"

DEFAULT_CORS_ORIGINS = "http://localhost:5173"


def parse_cors_origins(value: str) -> list[str]:
    """Split a comma-separated list of origins, ignoring blanks and spaces."""
    return [origin.strip() for origin in value.split(",") if origin.strip()]


# Browser origins allowed to call the API, for the frontend. Comma separated.
CORS_ORIGINS = parse_cors_origins(
    os.environ.get("WALLETLEDGER_CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
)
