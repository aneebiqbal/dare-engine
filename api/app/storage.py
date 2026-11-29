"""Storage interface: local disk by default, S3-compatible as an option.

Large files are streamed from disk to the driver; nothing is held in memory.
"""
from __future__ import annotations

import os
import pathlib
import shutil

from .config import settings


class LocalStorage:
    def __init__(self, root: str):
        self.root = pathlib.Path(root)

    def _path(self, key: str) -> pathlib.Path:
        # Keys are relative paths; reject anything that escapes the root.
        return local_path(key, self.root)

    def ensure_bucket(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)


def local_path(key: str, root: pathlib.Path | None = None) -> pathlib.Path:
    """Resolve a storage key and prove it stays inside the root directory."""
    base = pathlib.Path(root if root is not None else settings.storage_local_dir).resolve()
    path = (base / key).resolve()
    if path != base and base not in path.parents:
        raise ValueError(f"unsafe storage key: {key!r}")
    return path

    def ensure_bucket(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def put_file(self, key: str, path: str) -> None:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)

    def get_file(self, key: str, path: str) -> None:
        dest = pathlib.Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self._path(key), dest)

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete_prefix(self, prefix: str) -> None:
        directory = self._path(prefix)
        if directory.is_dir():
            shutil.rmtree(directory, ignore_errors=True)
        elif directory.is_file():
            directory.unlink(missing_ok=True)

    def list_keys(self, prefix: str = "") -> list[str]:
        base = self._path(prefix) if prefix else self.root
        if not base.exists():
            return []
        if base.is_file():
            return [prefix]
        return sorted(
            str(p.relative_to(self.root)) for p in base.rglob("*") if p.is_file()
        )

    def size(self, key: str) -> int:
        return self._path(key).stat().st_size

    def read_text(self, key: str) -> str:
        return self._path(key).read_text()

    def usage_bytes(self) -> int:
        return sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())


class S3Storage:
    def __init__(self) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = settings.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=Config(s3={"addressing_style": "path"}),
        )
        self.client.meta.events.register(
            "before-send", lambda request, **kwargs: request.headers.pop("Expect", None)
        )

    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except self.client.exceptions.NoSuchBucket:
            self.client.create_bucket(Bucket=self.bucket)

    def put_file(self, key: str, path: str) -> None:
        self.client.upload_file(path, self.bucket, key)

    def get_file(self, key: str, path: str) -> None:
        pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.client.download_file(self.bucket, key, path)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    def delete_prefix(self, prefix: str) -> None:
        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                self.client.delete_object(Bucket=self.bucket, Key=obj["Key"])

    def list_keys(self, prefix: str = "") -> list[str]:
        paginator = self.client.get_paginator("list_objects_v2")
        keys = []
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys += [o["Key"] for o in page.get("Contents", [])]
        return sorted(keys)

    def size(self, key: str) -> int:
        return int(self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"])

    def read_text(self, key: str) -> str:
        obj = self.client.get_object(Bucket=self.bucket, Key=key)
        return obj["Body"].read().decode("utf-8", "replace")

    def usage_bytes(self) -> int:
        paginator = self.client.get_paginator("list_objects_v2")
        total = 0
        for page in paginator.paginate(Bucket=self.bucket):
            total += sum(int(o.get("Size", 0)) for o in page.get("Contents", []))
        return total


_storage = None


def get_storage():
    global _storage
    if _storage is None:
        if settings.storage_driver == "s3":
            _storage = S3Storage()
        else:
            _storage = LocalStorage(settings.storage_local_dir)
    return _storage


# Backwards-compatible module functions (the app used these directly).
def put_file(key: str, path: str) -> None:
    get_storage().put_file(key, path)


def get_file(key: str, path: str) -> None:
    get_storage().get_file(key, path)


def delete_prefix(prefix: str) -> None:
    get_storage().delete_prefix(prefix)


def exists(key: str) -> bool:
    return get_storage().exists(key)


def list_keys(prefix: str = "") -> list[str]:
    return get_storage().list_keys(prefix)


def read_text(key: str) -> str:
    return get_storage().read_text(key)


def ensure_bucket() -> None:
    get_storage().ensure_bucket()
