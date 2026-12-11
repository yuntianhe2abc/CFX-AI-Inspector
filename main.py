from fastapi import FastAPI
from api.routers import validator_api
import uvicorn
from api.routers.exceptions import (
    http_error_handler,
    validation_exception_handler,
    global_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from cfx_examiner.utils.logger import setup_logging

app = FastAPI(title="CFX AI Inspector")

app.include_router(validator_api.router)
app.add_exception_handler(StarletteHTTPException, http_error_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, global_exception_handler)

setup_logging()

if __name__ == "__main__":
    print("MAIN STARTING")

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        timeout_keep_alive=120,
        timeout_graceful_shutdown=2,
    )
