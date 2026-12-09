import fnmatch
import re


def normalize_file_patterns(patterns: list[str] | None) -> list[str] | None:
    """Validate repo-relative glob patterns; return None when no pattern is given."""
    if not patterns:
        return None
    normalized: list[str] = []
    for raw in patterns:
        pattern = str(raw).strip().replace("\\", "/")
        if not pattern:
            raise ValueError("file pattern must not be empty")
        if pattern.startswith("/") or re.match(r"^[A-Za-z]:", pattern):
            raise ValueError(f"file pattern must be a repo-relative path: {raw}")
        if ".." in pattern.split("/"):
            raise ValueError(f"file pattern must not contain '..': {raw}")
        if pattern.endswith("/"):
            pattern += "*"
        normalized.append(pattern)
    return normalized


def matches_file_patterns(rel_path: str, patterns: list[str]) -> bool:
    """Same semantics as huggingface_hub allow_patterns: fnmatchcase on the repo-relative path."""
    path = rel_path.replace("\\", "/")
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)
