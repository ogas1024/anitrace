from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str
    operation_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def error_response(request: Request, status: int, code: str, message: str):
    request_id = request.state.request_id
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(error=ErrorDetail(
            code=code, message=message, request_id=request_id,
        )).model_dump(),
        headers={"X-Request-ID": request_id, "Cache-Control": "no-store"},
    )
