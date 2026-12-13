"""
Cloudflare R2 + Bounded Local Disk Audio Cache for TTS synthesis.

Key format: sha256(normalized_text + "|" + lang + "|" + voice_id)

When R2 env vars (`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`,
`R2_BUCKET_NAME`) are present, audio bytes are cached in Cloudflare R2 using
a boto3 S3-compatible client (`https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com`).
If `R2_PUBLIC_BASE_URL` is configured, a public URL is also returned; otherwise
a presigned URL can be generated when requested.

When R2 env vars are absent (local dev / tests), falls back cleanly to a
bounded local disk LRU cache under `backend/.cache/tts` (max 200 files).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("tts_cache")

DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "tts"
DEFAULT_MAX_FILES = 200


def build_cache_key(normalized_text: str, lang: str, voice_id: str) -> str:
    """Compute SHA-256 cache key from normalized_text | lang | voice_id."""
    payload = f"{normalized_text}|{lang}|{voice_id}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _ext_for_mime(audio_mime: str) -> str:
    mime = (audio_mime or "").lower()
    if "wav" in mime:
        return "wav"
    return "mp3"


def _mime_for_ext(ext: str) -> str:
    return "audio/wav" if ext.lower().lstrip(".") == "wav" else "audio/mpeg"


class TTSAudioCache:
    """Two-mode persistent TTS audio cache: Cloudflare R2 (prod) or bounded local LRU disk (dev/test)."""

    def __init__(
        self,
        cache_dir: Optional[Path] = None,
        max_files: int = DEFAULT_MAX_FILES,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else DEFAULT_CACHE_DIR
        self.max_files = max(1, int(max_files))
        self._s3_client: Any = None
        self._s3_config_sig: Optional[tuple[str, str, str, str]] = None

    @staticmethod
    def _r2_env() -> Optional[Dict[str, str]]:
        account_id = os.getenv("R2_ACCOUNT_ID", "").strip()
        access_key = os.getenv("R2_ACCESS_KEY_ID", "").strip()
        secret_key = os.getenv("R2_SECRET_ACCESS_KEY", "").strip()
        bucket = os.getenv("R2_BUCKET_NAME", "").strip()
        if not (account_id and access_key and secret_key and bucket):
            return None
        public_base = os.getenv("R2_PUBLIC_BASE_URL", "").strip().rstrip("/")
        return {
            "account_id": account_id,
            "access_key": access_key,
            "secret_key": secret_key,
            "bucket": bucket,
            "public_base_url": public_base,
        }

    def is_r2_enabled(self) -> bool:
        return self._r2_env() is not None

    def _get_r2_client(self, env: Dict[str, str]) -> Any:
        sig = (env["account_id"], env["access_key"], env["secret_key"], env["bucket"])
        if self._s3_client is not None and self._s3_config_sig == sig:
            return self._s3_client
        import boto3  # lazy import so local dev/tests work without boto3 installed

        endpoint = f"https://{env['account_id']}.r2.cloudflarestorage.com"
        self._s3_client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=env["access_key"],
            aws_secret_access_key=env["secret_key"],
            region_name="auto",
        )
        self._s3_config_sig = sig
        return self._s3_client

    def _ensure_cache_dir(self) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _disk_paths(self, key: str, ext: str) -> tuple[Path, Path]:
        return (self.cache_dir / f"{key}.{ext}", self.cache_dir / f"{key}.meta.json")

    def _evict_lru_if_needed(self) -> None:
        if not self.cache_dir.exists():
            return
        audio_files = [
            p for p in self.cache_dir.iterdir()
            if p.is_file() and p.suffix in (".mp3", ".wav")
        ]
        if len(audio_files) <= self.max_files:
            return
        audio_files.sort(key=lambda p: p.stat().st_mtime)
        excess = len(audio_files) - self.max_files
        for victim in audio_files[:excess]:
            try:
                victim.unlink(missing_ok=True)
                meta = self.cache_dir / f"{victim.stem}.meta.json"
                meta.unlink(missing_ok=True)
            except OSError:
                pass

    def _build_r2_url(self, client: Any, env: Dict[str, str], object_key: str) -> Optional[str]:
        if env["public_base_url"]:
            return f"{env['public_base_url']}/{object_key}"
        try:
            return client.generate_presigned_url(
                "get_object",
                Params={"Bucket": env["bucket"], "Key": object_key},
                ExpiresIn=3600,
            )
        except Exception:
            return None

    def get(self, normalized_text: str, lang: str, voice_id: str) -> Optional[Dict[str, Any]]:
        key = build_cache_key(normalized_text, lang, voice_id)
        env = self._r2_env()
        if env is not None:
            try:
                client = self._get_r2_client(env)
                for ext in ("mp3", "wav"):
                    object_key = f"tts/{key}.{ext}"
                    try:
                        obj = client.get_object(Bucket=env["bucket"], Key=object_key)
                        body = obj["Body"].read()
                        if not body:
                            continue
                        content_type = obj.get("ContentType") or _mime_for_ext(ext)
                        meta = obj.get("Metadata") or {}
                        return {
                            "key": key,
                            "audio_bytes": body,
                            "audio_mime": content_type,
                            "provider": meta.get("provider", "r2_cache"),
                            "backend": "r2",
                            "url": self._build_r2_url(client, env, object_key),
                        }
                    except Exception:
                        continue
            except Exception as exc:
                logger.warning("[TTSCache] R2 read failed, falling back to local disk: %s", exc)

        # Local disk LRU fallback
        if not self.cache_dir.exists():
            return None
        for ext in ("mp3", "wav"):
            audio_path, meta_path = self._disk_paths(key, ext)
            if audio_path.is_file():
                try:
                    data = audio_path.read_bytes()
                    if not data:
                        continue
                    now = time.time()
                    try:
                        os.utime(audio_path, (now, now))
                    except OSError:
                        pass
                    audio_mime = _mime_for_ext(ext)
                    provider = "edge_tts"
                    if meta_path.is_file():
                        try:
                            meta = json.loads(meta_path.read_text(encoding="utf-8"))
                            audio_mime = meta.get("audio_mime") or audio_mime
                            provider = meta.get("provider") or provider
                        except Exception:
                            pass
                    return {
                        "key": key,
                        "audio_bytes": data,
                        "audio_mime": audio_mime,
                        "provider": provider,
                        "backend": "disk",
                        "url": None,
                    }
                except OSError:
                    continue
        return None

    def set(
        self,
        normalized_text: str,
        lang: str,
        voice_id: str,
        audio_bytes: bytes,
        audio_mime: str = "audio/mpeg",
        provider: str = "edge_tts",
    ) -> Dict[str, Any]:
        key = build_cache_key(normalized_text, lang, voice_id)
        ext = _ext_for_mime(audio_mime)
        env = self._r2_env()
        if env is not None:
            try:
                client = self._get_r2_client(env)
                object_key = f"tts/{key}.{ext}"
                client.put_object(
                    Bucket=env["bucket"],
                    Key=object_key,
                    Body=audio_bytes,
                    ContentType=audio_mime,
                    Metadata={"provider": provider, "lang": lang, "voice_id": voice_id},
                )
                return {
                    "key": key,
                    "backend": "r2",
                    "url": self._build_r2_url(client, env, object_key),
                }
            except Exception as exc:
                logger.warning("[TTSCache] R2 write failed, falling back to local disk: %s", exc)

        self._ensure_cache_dir()
        audio_path, meta_path = self._disk_paths(key, ext)
        audio_path.write_bytes(audio_bytes)
        meta_path.write_text(
            json.dumps(
                {
                    "key": key,
                    "lang": lang,
                    "voice_id": voice_id,
                    "audio_mime": audio_mime,
                    "provider": provider,
                    "updated_at": time.time(),
                }
            ),
            encoding="utf-8",
        )
        self._evict_lru_if_needed()
        return {"key": key, "backend": "disk", "url": None}

    def clear(self) -> None:
        if not self.cache_dir.exists():
            return
        for p in self.cache_dir.iterdir():
            if p.is_file():
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass


default_tts_cache = TTSAudioCache()


def get_cached_audio(normalized_text: str, lang: str, voice_id: str) -> Optional[Dict[str, Any]]:
    return default_tts_cache.get(normalized_text, lang, voice_id)


def store_cached_audio(
    normalized_text: str,
    lang: str,
    voice_id: str,
    audio_bytes: bytes,
    audio_mime: str = "audio/mpeg",
    provider: str = "edge_tts",
) -> Dict[str, Any]:
    return default_tts_cache.set(
        normalized_text=normalized_text,
        lang=lang,
        voice_id=voice_id,
        audio_bytes=audio_bytes,
        audio_mime=audio_mime,
        provider=provider,
    )


def clear_cache() -> None:
    default_tts_cache.clear()
