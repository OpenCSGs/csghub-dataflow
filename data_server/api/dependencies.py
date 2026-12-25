import re
from typing import Annotated

from fastapi import Header, HTTPException, status


# CSGHub user IDs are nanoids, not RFC 4122 UUIDs. Allow the nanoid alphabet
# (letters, digits, '-' and '_') while bounding the header value length.
_USER_UUID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


async def get_user_uuid(
    user_uuid: Annotated[str | None, Header(alias="User-UUID")] = None,
) -> str:
    value = (user_uuid or "").strip()
    if not value:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User-UUID header is missing",
        )

    if not _USER_UUID_PATTERN.fullmatch(value):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "Invalid User-UUID header: expected 1-64 characters "
                "using letters, digits, '-' or '_'"
            ),
        )

    return value
