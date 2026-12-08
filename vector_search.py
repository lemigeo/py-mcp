"""Qdrant 벡터 검색. 사용할 수 없으면 빈 결과를 돌려주고, 검색은 SQL 정렬만으로 동작한다."""
import os

import db  # .env 로드 및 로깅 설정
import embedding

ENABLED = os.environ.get("VECTOR_SEARCH", "1") != "0"
QDRANT_URL = os.environ.get("QDRANT_URL", "http://127.0.0.1:6333")
COLLECTION = os.environ.get("QDRANT_COLLECTION", "products")
TOP = int(os.environ.get("VECTOR_TOP", "200"))  # 유사도 순으로 정렬에 반영할 상품 수


def get_client():
    from qdrant_client import QdrantClient

    return QdrantClient(url=QDRANT_URL, timeout=5)


def similar(text: str, category_ids: list[int]) -> list[tuple[int, float]]:
    """category_ids에 속한 상품 중 text와 가까운 것 [(product_id, 유사도)], 가까운 순."""
    if not ENABLED or not text or not category_ids:
        return []
    try:
        from qdrant_client import models

        where = models.Filter(must=[models.FieldCondition(
            key="category_ids", match=models.MatchAny(any=[int(i) for i in category_ids]))])
        points = get_client().query_points(
            COLLECTION, query=embedding.embed([text])[0], query_filter=where, limit=TOP, with_payload=False
        ).points
    except Exception as e:  # noqa: BLE001 - 벡터 검색은 보조 기능이라 실패해도 검색을 계속한다
        db.log.warning("벡터 검색을 사용할 수 없어 제외합니다: %s", e)
        return []
    return [(int(p.id), float(p.score)) for p in points]
