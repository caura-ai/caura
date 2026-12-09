"""Shared configuration helpers for internal storage authentication."""

from __future__ import annotations

from pathlib import Path
from typing import Self

import httpx
from pydantic import BaseModel, Field, SecretStr, model_validator

STORAGE_SHARED_SECRET_REJECTION_DETAIL = "invalid storage service credentials"


def is_storage_shared_secret_rejection(response: httpx.Response) -> bool:
    """Return whether storage rejected its service-to-service credential."""
    if response.status_code != 401:
        return False
    try:
        payload = response.json()
    except (AttributeError, ValueError):
        return False
    return (
        isinstance(payload, dict)
        and payload.get("detail") == STORAGE_SHARED_SECRET_REJECTION_DETAIL
    )


def read_shared_secret_file(
    path: str, *, env_name: str = "CORE_STORAGE_SHARED_SECRET_FILE"
) -> str:
    """Read a non-empty shared secret from ``path`` when one is configured.

    ``env_name`` is the setting that named the file, for the error message; the
    admin key reads its file through here too.
    """
    if not path:
        return ""
    try:
        secret = Path(path).read_text().strip()
    except OSError as exc:
        raise ValueError(f"cannot read {env_name}: {exc}") from exc
    if not secret:
        raise ValueError(f"{env_name} is empty")
    return secret


class StorageSecretSettings(BaseModel):
    """The core-storage-api shared secret, for each service's ``Settings``.

    core-api, core-storage-api and core-worker all mix this in, so the secret
    is read the same way everywhere: ``CORE_STORAGE_SHARED_SECRET`` when set,
    otherwise the file ``CORE_STORAGE_SHARED_SECRET_FILE`` names (a mounted
    secret), otherwise empty. Each service decides what an empty secret means.
    """

    core_storage_shared_secret: SecretStr = Field(
        default=SecretStr(""), repr=False, exclude=True
    )
    core_storage_shared_secret_file: str = ""

    @model_validator(mode="after")
    def resolve_core_storage_shared_secret(self) -> Self:
        if not self.core_storage_shared_secret.get_secret_value():
            self.core_storage_shared_secret = SecretStr(
                read_shared_secret_file(self.core_storage_shared_secret_file)
            )
        return self
