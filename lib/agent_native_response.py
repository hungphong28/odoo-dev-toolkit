"""Conservative native JSON response adapter. Never grants execution."""
import hashlib
import json

MAX_BYTES = 8 * 1024 * 1024

def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("DUPLICATE_JSON_KEY")
        result[key] = value
    return result

def _invalid_constant(value):
    raise ValueError("NONFINITE_JSON")

def normalize(provider, raw, exit_code, *, expected_marker=None):
    if provider not in ("claude", "antigravity"):
        raise ValueError("UNSUPPORTED_PROVIDER")
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("INVALID_RESPONSE_SIZE")
    if exit_code is not None and (type(exit_code) is not int or not 0 <= exit_code <= 255):
        raise ValueError("INVALID_EXIT_CODE")
    if expected_marker is not None and (not isinstance(expected_marker, str) or not expected_marker):
        raise ValueError("INVALID_MARKER")
    data = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_constant)
    if not isinstance(data, dict):
        raise ValueError("INVALID_RESPONSE_SHAPE")
    if provider == "claude":
        content = data.get("result")
        ok = (data.get("type") == "result" and data.get("subtype") == "success"
              and data.get("is_error") is False)
    else:
        content = data.get("response")
        ok = data.get("status") == "SUCCESS"
    ok = ok and isinstance(content, str) and bool(content.strip())
    if expected_marker is not None:
        ok = ok and content.strip() == expected_marker
    return dict(provider=provider, exit_code=exit_code,
                response_sha256=hashlib.sha256(raw).hexdigest(),
                native_success=bool(ok),
                code="completed" if ok and exit_code == 0 else "unknown",
                source="verified_adapter" if exit_code is not None else "historical_response",
                execution_authorized=False)

def decision(record, statuses, *, effects_reconciled=False):
    """Missing exit code is not evidence that an execution exited."""
    from agent_route import route
    if record["exit_code"] is None:
        return dict(action="RECONCILE", execution_authorized=False, approval_inherited=False)
    return route(record, statuses, execution_state="exited",
                 effects_reconciled=effects_reconciled)
