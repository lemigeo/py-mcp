"""상품을 임베딩해 Qdrant에 색인한다. MySQL은 읽기만 한다.

  python build_index.py --category-ids 70      # 해당 category_id(하위 포함) 상품만
  python build_index.py                        # 전체 상품
  python build_index.py --recreate             # 색인을 지우고 다시 만든다

상품, 카테고리, 키워드가 바뀌면 다시 실행해야 한다.
"""
import argparse
import html
import logging
import sys
import threading
from datetime import datetime

import db
import embedding
import vector_search

BATCH = 32
MAX_KEYWORDS_PER_PRODUCT = 15
# 상품의 내용과 무관한 판매 조건 태그는 임베딩에서 뺀다
NOISE = ("무료취소", "유연취소", "예약확정", "특가", "할인", "얼리버드")
log = logging.getLogger("py-mcp.index")


def load_batch(after_id: int, category_ids: list[int]) -> list[dict]:
    cte, where, params = "", "", []
    if category_ids:
        marks = ",".join(["%s"] * len(category_ids))
        cte = (f"WITH RECURSIVE cat AS (SELECT category_id AS id FROM category WHERE category_id IN ({marks}) "
               "UNION SELECT c.category_id FROM category c JOIN cat ON c.parent_id = cat.id) ")
        where = "AND p.id IN (SELECT product_id FROM product_category WHERE category_id IN (SELECT id FROM cat)) "
        params = list(category_ids)
    sql = f"{cte}SELECT p.id, p.name FROM product p WHERE p.id > %s {where}ORDER BY p.id LIMIT %s"
    return db.query(sql, (*params, after_id, BATCH), limit=BATCH)


def load_details(ids: list[int]) -> tuple[dict, dict, dict]:
    """상품별 (category_id 목록, 지역 이름 목록, 키워드 목록)."""
    marks = ",".join(["%s"] * len(ids))
    cats: dict[int, list[int]] = {}
    regions: dict[int, list[str]] = {}
    words: dict[int, list[str]] = {}
    for r in db.query(
            "SELECT pc.product_id, pc.category_id, c.name, c.parent_id FROM product_category pc "
            f"LEFT JOIN category c ON c.category_id = pc.category_id WHERE pc.product_id IN ({marks})",
            tuple(ids), limit=20000):
        cats.setdefault(r["product_id"], []).append(int(r["category_id"]))
        if r["parent_id"] is not None:  # 최상위 카테고리는 쓰지 않는다
            regions.setdefault(r["product_id"], []).append(r["name"])
    for r in db.query(
            "SELECT pk.product_id, k.name FROM product_keyword pk JOIN keyword k ON k.id = pk.keyword_id "
            f"WHERE pk.product_id IN ({marks}) ORDER BY pk.product_id, k.id", tuple(ids), limit=20000):
        if not any(n in r["name"] for n in NOISE):
            words.setdefault(r["product_id"], []).append(r["name"])
    return cats, regions, words


def to_text(name: str, regions: list[str], keywords: list[str]) -> str:
    parts = [html.unescape(name).strip()]
    if regions:
        parts.append("지역: " + ", ".join(dict.fromkeys(regions)))
    if keywords:
        parts.append("키워드: " + ", ".join(list(dict.fromkeys(keywords))[:MAX_KEYWORDS_PER_PRODUCT]))
    return " | ".join(parts)


def build(category_ids: list[int], recreate: bool, client=None, on_progress=None) -> int:
    from qdrant_client import models

    client = client or vector_search.get_client()
    name = vector_search.COLLECTION
    if recreate and client.collection_exists(name):
        client.delete_collection(name)
    total, last = 0, -1
    while rows := load_batch(last, category_ids):
        cats, regions, words = load_details([r["id"] for r in rows])
        vectors = embedding.embed([to_text(r["name"], regions.get(r["id"], []), words.get(r["id"], []))
                                   for r in rows])
        if not client.collection_exists(name):
            client.create_collection(name, vectors_config=models.VectorParams(
                size=len(vectors[0]), distance=models.Distance.COSINE))
        client.upsert(name, points=[
            models.PointStruct(id=r["id"], vector=v, payload={"category_ids": cats.get(r["id"], [])})
            for r, v in zip(rows, vectors)])
        total += len(rows)
        last = rows[-1]["id"]
        log.info("색인 %d건 (마지막 id %d)", total, last)
        if on_progress:
            on_progress(total)
    return total


# 백그라운드 전체 색인 상태. 서버 프로세스 메모리에만 두므로 재시작하면 idle로 돌아간다.
_job = {"state": "idle", "indexed": 0, "total": None, "started_at": None, "finished_at": None, "error": None}
_job_lock = threading.Lock()


def job_status() -> dict:
    with _job_lock:
        return dict(_job)


def _update_job(**values) -> None:
    with _job_lock:
        _job.update(values)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _run_job() -> None:
    try:
        _update_job(total=db.query("SELECT COUNT(*) AS n FROM product")[0]["n"])
        total = build([], False, on_progress=lambda n: _update_job(indexed=n))
        _update_job(state="done", indexed=total, finished_at=_now())
        log.info("전체 색인 완료: %d건", total)
    except Exception as e:  # noqa: BLE001 - 실패 원인은 상태 조회로 알려준다
        log.exception("전체 색인 실패")
        _update_job(state="error", error=str(e), finished_at=_now())


def start_job() -> dict:
    """전체 상품 색인을 백그라운드로 시작한다. 이미 실행 중이면 새로 시작하지 않는다."""
    with _job_lock:
        started = _job["state"] != "running"
        if started:
            _job.update(state="running", indexed=0, total=None, started_at=_now(), finished_at=None, error=None)
    if started:
        threading.Thread(target=_run_job, name="vector-index", daemon=True).start()
    return {"started": started, **job_status()}


def main() -> int:
    ap = argparse.ArgumentParser(description="상품 벡터 색인")
    ap.add_argument("--category-ids", default="", help="쉼표로 구분한 category_id (생략하면 전체)")
    ap.add_argument("--recreate", action="store_true", help="기존 색인을 지우고 다시 만든다")
    a = ap.parse_args()
    db.log.setLevel(logging.WARNING)  # 배치마다 SQL이 출력되지 않게
    log.setLevel(logging.INFO)
    total = build([int(x) for x in a.category_ids.split(",") if x.strip()], a.recreate)
    log.info("완료: %d건", total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
