from fastapi import APIRouter, Header, HTTPException, status
from typing import Annotated
from data_server.logic.models import Recipe
from data_server.logic.config import TEMPLATE_DIR, build_templates
import pathlib
import os
import re
import uuid

router = APIRouter()

# Template ids are single path segments built from a user id and a uuid, or the
# name of a builtin template file. Anything else must not reach the filesystem.
_TEMPLATE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _resolve_template_path(template_id: str) -> str:
    """Return the yaml path for a template id, rejecting unsafe ids."""
    if not _TEMPLATE_ID_PATTERN.fullmatch(template_id) or ".." in template_id:
        raise HTTPException(status_code=400, detail="Invalid template id.")
    base_dir = pathlib.Path().resolve()
    return os.path.join(base_dir, TEMPLATE_DIR, template_id + '.yaml')


@router.get("", response_model_exclude_none=True)
async def templates(
    user_id: Annotated[str | None, Header(alias="User-Id")] = None, 
    isadmin: Annotated[bool | None, Header(alias="isadmin")] = None
) -> list[Recipe]:
    try:
        return build_templates(user_id, isadmin)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@router.post("")
async def create_template(
    template: Recipe, 
    user_id: Annotated[str | None, Header(alias="User-Id")] = None
):
    try:
        """
        1. Create template from scratch, no template_id
        2. Create based on buildin template, no template_id
        3. Update user created template, has template_id
        """
        template_uuid = ''
        if not template.template_id:
            template_uuid = user_id + "_" + str(uuid.uuid4())
            template.template_id = template_uuid
        else:
            template_uuid = template.template_id

        # make sure the "buildin" is false
        template.buildin = False
        base_dir = pathlib.Path().resolve()
        template_path = os.path.join(
            base_dir, TEMPLATE_DIR, template_uuid + '.yaml')
        with open(template_path, "w") as file:
            file.write(template.yaml())
        return {"msg": "successful create"}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@router.delete("/{template_id}")
async def remove_template(
    template_id: str, 
    user_id: Annotated[str | None, Header(alias="User-Id")] = None, 
    isadmin: Annotated[bool | None, Header(alias="isadmin")] = None
):
    template_path = _resolve_template_path(template_id)

    # Report a missing template as 404 before checking ownership, otherwise a
    # user cannot tell "does not exist" from "belongs to someone else".
    if not os.path.isfile(template_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template {template_id} not found."
        )

    if not isadmin and template_id.split("_")[0] != user_id:
        raise HTTPException(status_code=403, detail="You cannot delete template not belong to you.")

    try:
        os.remove(template_path)
    except FileNotFoundError:
        # The template disappeared between the existence check and the delete.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template {template_id} not found."
        )
    except OSError as e:
        # Only operational failures are reported as 500; HTTPException raised
        # above must never be swallowed and re-labelled as a server error.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete template {template_id}: {e}"
        )

    return {"detail": "Successfully deleted."}
