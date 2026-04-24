import json
import os
import tempfile
from typing import Any, Dict, List, Optional

from botocore.exceptions import ClientError

from app.core.config import settings
from app.utils.s3_utils import get_s3_client


def _cleaned_prefix() -> str:
    prefix = (getattr(settings, "S3_CLEANED_PREFIX", None) or "cleaned/").lstrip("/")
    if not prefix.endswith("/"):
        prefix += "/"
    return prefix


def list_doc_ids() -> List[str]:
    """
    List doc_ids under s3://{bucket}/cleaned/{doc_id}/
    """
    bucket = settings.S3_BUCKET_NAME
    s3 = get_s3_client()
    prefix = _cleaned_prefix()

    paginator = s3.get_paginator("list_objects_v2")
    doc_ids: set[str] = set()

    for page in paginator.paginate(Bucket=bucket, Prefix=prefix, Delimiter="/"):
        for cp in page.get("CommonPrefixes", []):
            p = (cp.get("Prefix") or "").removeprefix(prefix).strip("/")
            if p:
                doc_ids.add(p)

    return sorted(doc_ids)


def get_paths(doc_id: str) -> Dict[str, str]:
    base = f"{_cleaned_prefix()}{doc_id}/"
    return {
        "md": base + "cleaned.md",
        "pdf": base + "cleaned.pdf",
        "json": base + "cleaned.json",
    }


def s3_exists(key: str, bucket: Optional[str] = None) -> bool:
    bucket = bucket or settings.S3_BUCKET_NAME
    s3 = get_s3_client()
    try:
        s3.head_object(Bucket=bucket, Key=key)
        return True
    except ClientError as e:
        code = (e.response or {}).get("Error", {}).get("Code")
        if code in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


def read_text_from_s3(key: str, bucket: Optional[str] = None, encoding: str = "utf-8") -> str:
    bucket = bucket or settings.S3_BUCKET_NAME
    s3 = get_s3_client()
    obj = s3.get_object(Bucket=bucket, Key=key)
    raw = obj["Body"].read()
    return raw.decode(encoding, errors="replace")


def read_json_from_s3(key: str, bucket: Optional[str] = None) -> Dict[str, Any]:
    text = read_text_from_s3(key, bucket=bucket)
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {"_value": parsed}
    except json.JSONDecodeError:
        return {}


def download_s3_to_tempfile(key: str, *, suffix: str, bucket: Optional[str] = None) -> str:
    """
    Download S3 object to a local temp file. Caller deletes.
    """
    bucket = bucket or settings.S3_BUCKET_NAME
    s3 = get_s3_client()
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    try:
        s3.download_file(bucket, key, path)
        return path
    except Exception:
        try:
            os.remove(path)
        except Exception:
            pass
        raise

