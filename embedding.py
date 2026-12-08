"""Ollama 임베딩 호출. 색인(build_index.py)과 검색(vector_search.py)이 같은 모델을 써야 한다."""
import json
import os
import urllib.request

import llm_client

EMBED_MODEL = os.environ.get("EMBED_MODEL", "bge-m3")


def embed(texts: list[str]) -> list[list[float]]:
    host = llm_client.normalize_ollama_host(os.environ.get("OLLAMA_HOST"))
    req = urllib.request.Request(
        f"{host}/api/embed",
        data=json.dumps({"model": EMBED_MODEL, "input": texts}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=float(os.environ.get("OLLAMA_TIMEOUT", "60"))) as r:
        vectors = json.load(r).get("embeddings") or []
    if len(vectors) != len(texts):
        raise RuntimeError(f"임베딩 개수가 다릅니다: 요청 {len(texts)}, 응답 {len(vectors)}")
    return vectors
