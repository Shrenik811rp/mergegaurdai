"""Dynamic embedding service with dimension normalization and deterministic fallback."""

import hashlib
import math
import re
from collections.abc import Sequence
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.services.model_discovery import DiscoveredModel
from app.services.model_registry import ModelRegistryService

_TOKEN_RE = re.compile(r"[a-z0-9_]+")
LOCAL_FALLBACK_EMBEDDING_MODEL = "local/deterministic-hash"


def normalize_vector(vector: Sequence[float], target_dim: int) -> list[float]:
    """Project/truncate or zero-pad a vector to target_dim and L2-normalize it."""
    if target_dim <= 0:
        raise ValueError("target_dim must be positive")

    truncated = [float(v) for v in vector[:target_dim]]
    if len(truncated) < target_dim:
        truncated.extend([0.0] * (target_dim - len(truncated)))

    norm = math.sqrt(sum(v * v for v in truncated))
    if norm == 0.0:
        return truncated
    return [v / norm for v in truncated]


def deterministic_hash_embedding(text: str, target_dim: int) -> list[float]:
    """Compute a deterministic, L2-normalized hashed token/trigram embedding."""
    acc = [0.0] * target_dim
    lowered = text.lower()
    tokens = _TOKEN_RE.findall(lowered)
    features: list[str] = list(tokens)

    for tok in tokens:
        if len(tok) >= 3:
            features.extend(tok[i : i + 3] for i in range(len(tok) - 2))

    if not features:
        features = [lowered or "empty"]

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "little") % target_dim
        sign = 1.0 if (digest[4] % 2 == 0) else -1.0
        acc[bucket] += sign

    return normalize_vector(acc, target_dim)


class EmbeddingService:
    """Resolves tier:embedding dynamically and normalizes vectors to target dimension."""

    def __init__(
        self,
        settings: Settings | None = None,
        registry: ModelRegistryService | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._registry = registry or ModelRegistryService(
            settings=self._settings,
            http_client=http_client,
        )
        self._http_client = http_client
        self._logger = get_logger("app.rag.embeddings")

    async def embed_texts(self, texts: list[str]) -> tuple[list[list[float]], str]:
        """Embed a batch of texts, returning (normalized_vectors, embedding_model_id)."""
        if not texts:
            return [], LOCAL_FALLBACK_EMBEDDING_MODEL

        dim = self._settings.embedding_dimension
        try:
            candidates = await self._registry.get_candidates_for_tier("tier:embedding")
        except Exception as exc:
            self._logger.warning("embedding_tier_resolution_failed", error=str(exc))
            candidates = []

        for candidate in candidates:
            try:
                raw_vectors = await self._call_provider_embeddings(candidate, texts)
                normalized = [normalize_vector(vec, dim) for vec in raw_vectors]
                return normalized, candidate.canonical_id
            except Exception as exc:
                self._logger.warning(
                    "embedding_provider_failed_falling_back",
                    provider=candidate.provider,
                    model_id=candidate.model_id,
                    error=str(exc),
                )

        fallback_vectors = [deterministic_hash_embedding(t, dim) for t in texts]
        return fallback_vectors, LOCAL_FALLBACK_EMBEDDING_MODEL

    async def _call_provider_embeddings(
        self, candidate: DiscoveredModel, texts: list[str]
    ) -> list[list[float]]:
        if self._http_client is not None:
            return await self._dispatch_embeddings(self._http_client, candidate, texts)

        timeout = httpx.Timeout(self._settings.llm_request_timeout_sec)
        async with httpx.AsyncClient(timeout=timeout) as client:
            return await self._dispatch_embeddings(client, candidate, texts)

    async def _dispatch_embeddings(
        self,
        client: httpx.AsyncClient,
        candidate: DiscoveredModel,
        texts: list[str],
    ) -> list[list[float]]:
        provider = candidate.provider
        if provider == "gemini":
            key = (
                self._settings.gemini_api_key.get_secret_value()
                if self._settings.gemini_api_key
                else ""
            )
            vectors: list[list[float]] = []
            url = (
                f"{self._settings.gemini_api_base_url.rstrip('/')}"
                f"/models/{candidate.model_id}:embedContent"
            )
            for text in texts:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": key},
                    json={"content": {"parts": [{"text": text}]}},
                )
                resp.raise_for_status()
                data: dict[str, Any] = resp.json()
                vectors.append([float(v) for v in data["embedding"]["values"]])
            return vectors

        if provider == "ollama":
            url = f"{self._settings.ollama_api_base_url.rstrip('/')}/api/embeddings"
            ollama_vecs: list[list[float]] = []
            for text in texts:
                resp = await client.post(
                    url,
                    json={"model": candidate.model_id, "prompt": text},
                )
                resp.raise_for_status()
                data = resp.json()
                ollama_vecs.append([float(v) for v in data["embedding"]])
            return ollama_vecs

        # OpenAI / OpenRouter compatible
        if provider == "openrouter":
            base = self._settings.openrouter_api_base_url.rstrip("/")
            key = (
                self._settings.openrouter_api_key.get_secret_value()
                if self._settings.openrouter_api_key
                else ""
            )
        else:
            base = self._settings.openai_api_base_url.rstrip("/")
            key = (
                self._settings.openai_api_key.get_secret_value()
                if self._settings.openai_api_key
                else ""
            )
        resp = await client.post(
            f"{base}/embeddings",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": candidate.model_id, "input": texts},
        )
        resp.raise_for_status()
        payload: dict[str, Any] = resp.json()
        return [[float(v) for v in item["embedding"]] for item in payload["data"]]
