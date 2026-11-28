"""OpenAPI tweaks: hide the spam-trap field, document the standard error responses, attach real examples."""

from .api import SERVER_ERROR_MESSAGE
from .api_examples import EXAMPLES

HONEYPOT_FIELD = "website"


def hide_honeypot_fields(result, generator, request, public):
    """Remove the anti-spam `website` field from the generated API docs.

    It is a trap for bots: real visitors never fill it in. If Swagger UI shows it, "Try it out"
    pre-fills it with "string", the server silently ignores the submission (by design it answers
    exactly like a real success), and whoever is testing sees a 201 but no data."""
    for schema in result.get("components", {}).get("schemas", {}).values():
        schema.get("properties", {}).pop(HONEYPOT_FIELD, None)
        if HONEYPOT_FIELD in schema.get("required", []):
            schema["required"].remove(HONEYPOT_FIELD)
    return result


VALIDATION_ERRORS = {
    "type": "object",
    "description": "Field-by-field validation errors: each key is a request field, each value a list of messages.",
    "additionalProperties": {"type": "array", "items": {"type": "string"}},
    "example": {"email": ["Enter a valid email address."], "name": ["This field may not be blank."]},
}
NULL = {"type": "object", "nullable": True, "description": "Always null here."}


def _ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def _envelope(kind, second_key, second_schema, description):
    return {
        "type": "object",
        "description": description,
        "required": ["status", "message", second_key],
        "properties": {
            "status": {"type": "string", "enum": [kind]},
            "message": {"type": "string", "description": "A short sentence that is safe to show to the visitor."},
            second_key: second_schema,
        },
    }


ERROR_RESPONSE = _envelope("error", "errors", NULL, "Any error. `errors` is null.")
ERROR_RESPONSE["example"] = {"status": "error", "message": "Not found.", "errors": None}
VALIDATION_ERROR_RESPONSE = _envelope(
    "error", "errors", _ref("ValidationErrors"), "A request with invalid fields (HTTP 400).")
VALIDATION_ERROR_RESPONSE["example"] = {"status": "error", "message": "Please correct the highlighted fields.",
                                        "errors": {"email": ["Enter a valid email address."]}}
THROTTLED_HEADERS = {"Retry-After": {"description": "Seconds until you may try again", "schema": {"type": "integer"}}}

ERROR_DESCRIPTIONS = {
    "400": "The request was not valid",
    "404": "Not found",
    "429": "Too many requests; wait for Retry-After seconds",
    "500": "Unexpected server error (the cause is in the server log)",
}


def _error_response(status, schema_name):
    response = {"description": ERROR_DESCRIPTIONS[status],
                "content": {"application/json": {"schema": _ref(schema_name)}}}
    if status == "429":
        response["headers"] = THROTTLED_HEADERS
    return response


def document_responses(result, generator, request, public):
    """Every public endpoint documents the common response format: success responses are wrapped in
    {status, message, data}, errors are {status, message, errors}, and the key responses carry a
    real example (apps/common/api_examples.py)."""
    schemas = result.setdefault("components", {}).setdefault("schemas", {})
    schemas["ValidationErrors"] = VALIDATION_ERRORS
    schemas["ErrorResponse"] = ERROR_RESPONSE
    schemas["ValidationErrorResponse"] = VALIDATION_ERROR_RESPONSE

    for path, item in result.get("paths", {}).items():
        for method, op in item.items():
            if method not in ("get", "post"):
                continue
            responses = op.setdefault("responses", {})
            params = {p["name"] for p in op.get("parameters", [])}

            # success: {status, message, data}
            for status, response in list(responses.items()):
                if status.startswith("2"):
                    content = response.get("content", {}).get("application/json", {})
                    inner = content.get("schema") or NULL
                    envelope = _envelope("success", "data", inner, "The common success format.")
                    response["content"] = {"application/json": {**content, "schema": envelope}}

            # the errors each endpoint can really return
            if method == "post" and "requestBody" in op:
                responses["400"] = _error_response("400", "ValidationErrorResponse")
                responses["429"] = _error_response("429", "ErrorResponse")
            if path.endswith("/status/"):
                responses["429"] = _error_response("429", "ErrorResponse")
            if "{" in path or "page" in params:
                responses["404"] = _error_response("404", "ErrorResponse")
            responses["500"] = _error_response("500", "ErrorResponse")
            responses["500"]["content"]["application/json"]["examples"] = {"server_error": {
                "summary": "Unexpected server error",
                "value": {"status": "error", "message": SERVER_ERROR_MESSAGE, "errors": None}}}

            for status, named in EXAMPLES.get(f"{method.upper()} {path}", {}).items():
                content = responses.get(status, {}).get("content", {}).get("application/json")
                if content is not None:
                    content["examples"] = {name: {"summary": e["summary"], "value": e["value"]} for name, e in named.items()}
    return result
