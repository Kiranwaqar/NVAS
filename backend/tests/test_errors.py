import asyncio
import json
import unittest

from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.schemas.auth import RegisterRequest
from app.services.errors import sanitize_validation_errors, validation_exception_handler

SECRET = "short-pw"  # rejected: under 12 characters


def registration_errors(**overrides):
    payload = {"username": "new-user", "email": "new@example.com", "password": SECRET, **overrides}
    try:
        RegisterRequest(**payload)
    except ValidationError as error:
        return error.errors()
    raise AssertionError("expected the payload to be rejected")


class ValidationErrorResponseTests(unittest.TestCase):
    def test_rejected_password_is_not_echoed_back(self):
        cleaned = sanitize_validation_errors(registration_errors())
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(cleaned[0]["type"], "string_too_short")
        self.assertEqual(cleaned[0]["loc"], ("password",))
        self.assertEqual(cleaned[0]["ctx"], {"min_length": 12})
        self.assertNotIn("input", cleaned[0])
        self.assertNotIn(SECRET, json.dumps(cleaned, default=str))

    def test_handler_returns_422_without_the_value(self):
        exc = RequestValidationError(registration_errors(role="admin"))
        response = asyncio.run(validation_exception_handler(None, exc))
        body = json.loads(response.body)
        self.assertEqual(response.status_code, 422)
        self.assertEqual({e["type"] for e in body["detail"]}, {"string_too_short", "extra_forbidden"})
        self.assertNotIn(SECRET, response.body.decode())
        self.assertNotIn('"admin"', response.body.decode())

    def test_non_json_context_values_are_stringified(self):
        cleaned = sanitize_validation_errors(
            [{"type": "value_error", "loc": ("body", "x"), "msg": "bad", "input": "secret",
              "ctx": {"error": ValueError("bad value")}}]
        )
        self.assertEqual(cleaned, [{"type": "value_error", "loc": ("body", "x"), "msg": "bad",
                                    "ctx": {"error": "bad value"}}])


if __name__ == "__main__":
    unittest.main()
