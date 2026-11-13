"""Shared UUID request identity and normalized-payload fingerprints."""
import hashlib
import json
from uuid import UUID
from ..security import APIError


def creation_identity(payload, key, actor_id=None):
    try:
        key = str(UUID(key))
    except (ValueError, TypeError, AttributeError):
        raise APIError(422, "validation_error", "Check the creation request.",
                       {"idempotency_key": "Provide a UUID in the Idempotency-Key header."}) from None
    if actor_id is not None:
        key = hashlib.sha256(f"{actor_id}:{key}".encode()).hexdigest()
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
    return key, fingerprint
