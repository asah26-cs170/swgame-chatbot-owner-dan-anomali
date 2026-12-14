import os
import threading
import time
from typing import Any, Optional
import httpx


class FSClientError(Exception):
    """Exception khusus ketika gagal mengambil data dari Backend Fullstack."""

    def __init__(self, message: str, status_code: Optional[int] = None, detail: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


class FSClient:
    """
    HTTP Client untuk mengakses endpoint read-only Backend Fullstack (/api/data/*)
    dengan dukungan connection pooling dan in-memory TTL cache singkat.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        cache_ttl: float = 20.0,
        timeout: float = 10.0,
    ) -> None:
        raw_base_url = (base_url or os.getenv("FS_API_BASE_URL", "http://localhost:4000")).rstrip("/")
        # Pastikan prefix /api/data konsisten meskipun env sudah atau belum menyertakannya
        if raw_base_url.endswith("/api/data"):
            self.base_url = raw_base_url
        else:
            self.base_url = f"{raw_base_url}/api/data"

        self.api_key = (api_key or os.getenv("SERVICE_API_KEY", "")).strip()
        if not self.api_key:
            raise ValueError("SERVICE_API_KEY belum diatur di environment variables.")

        self.cache_ttl = cache_ttl
        self._cache: dict[tuple[str, tuple[tuple[str, Any], ...]], tuple[float, Any]] = {}
        self._lock = threading.Lock()

        self._client = httpx.Client(
            base_url=self.base_url,
            headers={
                "X-Service-Key": self.api_key,
                "Accept": "application/json",
            },
            timeout=timeout,
        )

    def _build_cache_key(
        self, sub_endpoint: str, params: Optional[dict[str, Any]]
    ) -> tuple[str, tuple[tuple[str, Any], ...]]:
        clean_path = sub_endpoint.lstrip("/")
        if clean_path.startswith("api/data/"):
            clean_path = clean_path[len("api/data/") :]

        normalized_params = tuple(sorted((params or {}).items()))
        return (clean_path, normalized_params)

    def get(
        self,
        sub_endpoint: str,
        params: Optional[dict[str, Any]] = None,
        use_cache: bool = True,
    ) -> Any:
        """
        Mengambil data JSON dari GET /api/data/<sub_endpoint>.

        Contoh pemanggilan:
            fs_client.get("menu-catalog")
            fs_client.get("stock-opname", params={"branchId": "123"})
        """
        cache_key = self._build_cache_key(sub_endpoint, params)
        clean_path = cache_key[0]
        now = time.monotonic()

        if use_cache and self.cache_ttl > 0:
            with self._lock:
                cached = self._cache.get(cache_key)
                if cached is not None:
                    expires_at, payload = cached
                    if now < expires_at:
                        return payload
                    del self._cache[cache_key]

        try:
            response = self._client.get(f"/{clean_path}", params=params)
            response.raise_for_status()
            payload = response.json()
        except httpx.ConnectError as exc:
            raise FSClientError(
                f"Gagal terhubung ke server Backend FS di {self.base_url}. Pastikan server FS menyala."
            ) from exc
        except httpx.TimeoutException as exc:
            raise FSClientError(
                f"Request ke /api/data/{clean_path} melewati batas waktu (timeout)."
            ) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            try:
                err_body = exc.response.json()
            except ValueError:
                err_body = exc.response.text

            if status == 401:
                hint = "Periksa kecocokan SERVICE_API_KEY atau middleware autentikasi rute /api/data di FS."
            elif status == 404:
                hint = f"Sub-endpoint '/api/data/{clean_path}' tidak ditemukan di Backend FS."
            else:
                hint = "Backend FS mengembalikan error."

            raise FSClientError(
                f"HTTP {status} saat mengakses /api/data/{clean_path}: {hint}",
                status_code=status,
                detail=err_body,
            ) from exc
        except ValueError as exc:
            raise FSClientError(
                f"Respons dari /api/data/{clean_path} bukan format JSON yang valid."
            ) from exc

        if use_cache and self.cache_ttl > 0:
            with self._lock:
                self._cache[cache_key] = (time.monotonic() + self.cache_ttl, payload)

        return payload

    def clear_cache(self) -> None:
        """Menghapus seluruh cache secara manual (berguna saat testing)."""
        with self._lock:
            self._cache.clear()

    def close(self) -> None:
        """Menutup connection pool httpx saat aplikasi FastAPI dimatikan."""
        self._client.close()


# Singleton instance untuk dipakai di repository.py dan tools.py
_fs_client_instance: Optional[FSClient] = None


def get_fs_client() -> FSClient:
    global _fs_client_instance
    if _fs_client_instance is None:
        _fs_client_instance = FSClient(cache_ttl=20.0)
    return _fs_client_instance


def close_fs_client() -> None:
    global _fs_client_instance
    if _fs_client_instance is not None:
        _fs_client_instance.close()
        _fs_client_instance = None