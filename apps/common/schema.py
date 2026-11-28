"""OpenAPI tweaks."""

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
