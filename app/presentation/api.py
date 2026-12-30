from fastapi import HTTPException
from fastapi.responses import JSONResponse


def unavailable(detail: str) -> HTTPException:
    return HTTPException(status_code=503, detail=detail)


def not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=404, detail=detail)


def conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=409, detail=detail)


def validation_error(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def api_status(enabled: bool, available: bool, limitations: list[str]) -> dict:
    return {
        "enabled": enabled,
        "available": available,
        "limitations": limitations,
    }


def json_error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})
