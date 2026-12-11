from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from loguru import logger


async def http_error_handler(request: Request, exc: StarletteHTTPException):
    logger.error(f"HTTP {exc.status_code} | {request.url} | {exc.detail}")
    return JSONResponse(
        status_code=exc.status_code,
        content={"message": exc.detail or "HTTP Error"},
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.error(f"Validation Error: {exc.errors()} | body={exc.body}")
    return JSONResponse(
        status_code=422,
        content={
            "message": "Invalid request parameters",
            "detail": exc.errors(),
        },
    )


async def global_exception_handler(request: Request, exc: Exception):
    logger.exception(f"Unhandled error: {exc}")
    return JSONResponse(
        status_code=500,
        content={"message": "Internal server error"},
    )
