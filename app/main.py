from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import CORS_ORIGINS
from app.retry import RetriesExhausted
from app.routes import router
from app.services import WalletError

app = FastAPI(title="WalletLedger")
app.include_router(router)
# Lets the browser frontend call the API from the listed origins. No cookies or
# other credentials are used, so none are allowed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Idempotency-Key"],
    expose_headers=["Retry-After"],
)


@app.exception_handler(WalletError)
def handle_wallet_error(request: Request, exc: WalletError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(RetriesExhausted)
def handle_retries_exhausted(request: Request, exc: RetriesExhausted) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "The database is busy. Please retry the request."},
        headers={"Retry-After": "1"},
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
