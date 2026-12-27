"""Bounded offline log presentation. Heuristic redaction, never transfer approval."""
import re

ERROR = re.compile(r"(?i)\b(?:traceback|exception|error|fatal|critical|denied|failed|failure|assertionerror|stop_on_fail)\b|\b[A-Z_]+=(?:FAIL|BLOCKED)\b")
WARNING = re.compile(r"(?i)\bwarn(?:ing)?\b")
SECRET = re.compile(r"""(?ix)
    (?:\b(?:password|passwd|pwd|db_password|api[-_ ]?key|api_secret|access_token|refresh_token|client_secret|secret_key|authorization|cookie|set-cookie|oauth[-_ ]?token|token|credential[s]?)\b\s*['"]?\s*[:=]|\bBearer\s+|\bBasic\s+)
    |\b(?:gh[pousr]_[\w-]{20,}|github_pat_[\w-]{20,}|sk-[\w-]{20,}|ya29\.[\w.-]{12,}|AIza[\w-]{35}|(?:AKIA|ASIA)[A-Z0-9]{16})
    |\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}
    |\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^@\s/]+@
    """)
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)")
BEGIN = re.compile(r"-----BEGIN [A-Z0-9 ]*(?:PRIVATE KEY|CERTIFICATE)-----")
END = re.compile(r"-----END [A-Z0-9 ]*(?:PRIVATE KEY|CERTIFICATE)-----")

def clean_lines(text):
    """Conservative line redaction before indexing or clipping; raw log stays separate."""
    private = False
    for original in text.splitlines():
        line = ANSI.sub("", original)
        line = "".join(c for c in line if c.isprintable() or c == "\t")
        if BEGIN.search(line):
            private = not bool(END.search(line))
            yield "[REDACTED]"
        elif private:
            if END.search(line):
                private = False
            yield "[REDACTED]"
        elif SECRET.search(line):
            yield "[REDACTED]"
        else:
            yield line[:1800] + (" [LINE CLIPPED]" if len(line) > 1800 else "")

def priority(lines):
    """Reserve budget for the last errors; warning and noise are lower priority."""
    seen = set()
    def emit(indices):
        for i in indices:
            if i not in seen:
                seen.add(i)
                yield i
    errors = [i for i, s in enumerate(lines) if ERROR.search(s)]
    warnings = [i for i, s in enumerate(lines) if WARNING.search(s)]
    yield from emit(reversed(errors))
    for i in reversed(errors):
        yield from emit(range(max(0,i-2),min(len(lines),i+5)))
    yield from emit(reversed(warnings))
    yield from emit(range(len(lines)-1,max(-1,len(lines)-11),-1))
    yield from emit(range(min(len(lines),5)))
