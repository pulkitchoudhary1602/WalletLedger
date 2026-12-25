from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.retry import RetriesExhausted
from app.routes import router
from app.services import WalletError

app = FastAPI(title="WalletLedger")
app.include_router(router)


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
