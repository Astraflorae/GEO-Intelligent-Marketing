from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def chinese_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    parts: list[str] = []
    for error in exc.errors():
        message = str(error.get("msg") or "")
        location = ".".join(str(item) for item in error.get("loc", ()) if item != "body")
        if location:
            parts.append(f"{location}: {message}" if message else location)
        elif message:
            parts.append(message)
    detail = "；".join(parts) if parts else "请求参数不正确。"
    return JSONResponse(status_code=422, content={"detail": detail})
