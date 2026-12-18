"""Validation error responses that never echo back what the client sent.

FastAPI's default 422 response includes each rejected value under "input".
For the registration and login forms that is the user's password, sent back
in clear text, where proxies, logs and the browser's error display can keep
it. This handler keeps the useful parts (where and why) and drops the value.
"""

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

KEPT_FIELDS = ("type", "loc", "msg", "ctx")


def sanitize_validation_errors(errors) -> list[dict]:
    """Each validation error reduced to type, loc, msg and ctx (no "input" or "url")."""
    cleaned = []
    for error in errors:
        item = {key: error[key] for key in KEPT_FIELDS if key in error}
        # ctx can hold an exception object (e.g. from a custom validator); keep it JSON-safe.
        if "ctx" in item:
            item["ctx"] = {k: v if isinstance(v, (str, int, float, bool)) or v is None else str(v)
                           for k, v in item["ctx"].items()}
        cleaned.append(item)
    return cleaned


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=jsonable_encoder({"detail": sanitize_validation_errors(exc.errors())}),
    )
