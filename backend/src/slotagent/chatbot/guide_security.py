"""Conservative credential detection for chat and outbound retrieval. No secret values logged."""
from __future__ import annotations

import re
import unicodedata

from slotagent.common.checks import CheckError, check_no_secrets

# Explicitly assigned values, not questions about safe credential handling.
_SECRET_VALUE = re.compile(
    r"(?:\b(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|client[_ -]?secret|password|passwd|private[_ -]?key|runner[_ -]?token|[a-z][a-z0-9_]*_api_key)\b|"
    r"비밀번호|패스워드|인증\s*(?:키|토큰)|개인\s*키|비밀\s*키|api\s*키|연결\s*코드)"
    r"(?:[\"']?\s*[:=]\s*[\"']?)(?:[^\s\"'`,;<>]{4,})", re.I,
)
_OTHER_SECRET = re.compile(
    r"(?:비밀번호|패스워드|인증\s*토큰|액세스\s*토큰|연결\s*코드)(?:는|은|이|가)\s+[A-Za-z0-9!@#$%^&*._+=/-]{6,}|"
    r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}|"
    r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}|"
    r"\b(?:https?|postgres(?:ql)?|mysql|redis|mongodb(?:\+srv)?)://[^\s/@:]+:[^\s/@]+@|"
    r"\bsk-(?:proj-|ant-|svcacct-)?[A-Za-z0-9_-]{20,}", re.I,
)


def sensitive_text(text: str) -> bool:
    if not isinstance(text, str):
        return False
    normalized = unicodedata.normalize("NFKC", text)
    try:
        check_no_secrets({"text": normalized})
    except CheckError:
        return True
    return bool(_SECRET_VALUE.search(normalized) or _OTHER_SECRET.search(normalized))
