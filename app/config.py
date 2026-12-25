import os

# Local development only: matches the credentials and port in docker-compose.yml.
DEV_DATABASE_URL = (
    "postgresql+psycopg://walletledger:walletledger@127.0.0.1:5435/walletledger"
)

DATABASE_URL = os.environ.get("DATABASE_URL", DEV_DATABASE_URL)

# For measurements only: with WALLETLEDGER_SINGLE_EXTERNAL=1, every deposit comes
# from the first external account instead of a random one of all ten.
SINGLE_EXTERNAL_ACCOUNT = os.environ.get("WALLETLEDGER_SINGLE_EXTERNAL") == "1"
