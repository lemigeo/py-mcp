# py-mcp

여행 상품 DB(MySQL)를 읽기 전용으로 노출하는 MCP(Model Context Protocol) 서버이다.
검색어에서 지역과 키워드를 뽑아 상품을 추천하고, 날씨(맑은 날)를 함께 안내한다.
키워드 검색과 벡터 검색을 함께 쓰고, 검색한 상품을 근거로 LLM이 추천 설명을 만든다 (RAG).

## 기술 스택

- Python 3.10 이상, MCP Python SDK
- MySQL 8.0 (Docker Compose), PyMySQL
- LLM: Claude API 또는 Ollama
- 벡터 검색: Qdrant, Ollama 임베딩(`bge-m3`)
- 날씨: Open-Meteo API
- 웹: Starlette, Uvicorn, HTML/JavaScript

## 아키텍처

```
브라우저 ─HTTP─▶ web.py (MCP 클라이언트) ─┐
Claude Code 등 MCP 클라이언트 ───────────┴─stdio─▶ server.py (MCP 서버)
                                                    └─▶ recommend.py ─▶ MySQL / Qdrant / LLM / Open-Meteo
```

| 파일 | 역할 |
|---|---|
| `server.py` | MCP 도구 정의 |
| `recommend.py` | 검색·추천 로직 |
| `db.py` | MySQL 읽기 전용 접속 |
| `embedding.py` | Ollama 임베딩 호출 |
| `vector_search.py` | Qdrant 유사 상품 검색 |
| `build_index.py` | 상품 벡터 색인 |
| `llm_client.py` | Claude / Ollama 호출 |
| `weather.py` | 날씨 조회와 맑은 정도 계산 |
| `web.py`, `static/index.html` | 웹 게이트웨이와 화면 |
| `fill_coordinates.py` | 카테고리 좌표 UPDATE SQL 생성 |
| `sql/schema.sql` | 테이블 정의 |

추천 검색 흐름:

1. 검색어에서 지역(카테고리)과 키워드를 찾는다. 이름이 그대로 없으면 LLM이 유추한다.
2. 일치 키워드 수, 검색어와의 벡터 유사도, score 순으로 상품을 5개씩 조회한다. Qdrant나 Ollama를 쓸 수 없으면 유사도는 빼고 조회한다.
3. 1페이지는 조회한 상품을 LLM에 넘겨 요약과 상품별 추천 이유를 만든다.
4. 지역의 날씨를 확인하고, 근처의 맑은 지역 상품을 함께 준다.

MCP 도구: `list_tables`, `describe_table`, `list_categories`, `get_products_by_categories`, `search_products`, `recommend_products`, `get_weather`, `filter_regions_by_weather`, `start_vector_index`, `get_vector_index_status`, `run_select`

웹 API: `GET /api/search?q=&mode=recommend|keyword&page=&date=YYYY-MM-DD`, `GET /api/health`, `POST /api/index`(전체 벡터 색인 시작), `GET /api/index`(색인 진행 상황)

## 환경변수

프로젝트 루트의 `.env` 또는 환경변수로 설정한다. `.env.example`을 복사해 시작한다.

| 이름 | 용도 | 필수 | 예시 형식 (기본값) |
|---|---|---|---|
| `MYSQL_HOST` | DB 주소 | 선택 | `127.0.0.1` |
| `MYSQL_PORT` | DB 포트 | 선택 | `4406` |
| `MYSQL_USER` | DB 계정 | 필수 | `<계정명>` |
| `MYSQL_PASSWORD` | DB 비밀번호 | 필수 | `<비밀번호>` |
| `MYSQL_DB` | DB 이름 | 필수 | `<DB명>` |
| `LLM_PROVIDER` | LLM 선택 | 선택 | `claude` 또는 `ollama` (`claude`) |
| `ANTHROPIC_API_KEY` | Claude API 키 | claude 사용 시 | `<API 키>` |
| `ANTHROPIC_MODEL` | Claude 모델 | 선택 | `claude-haiku-5-5` |
| `OLLAMA_HOST` | Ollama 주소 | 선택 | `http://127.0.0.1:11434` |
| `OLLAMA_MODEL` | Ollama 모델 | 선택 | `llama3.1:8b` |
| `OLLAMA_TIMEOUT` | Ollama 응답 제한(초) | 선택 | `60` |
| `OLLAMA_NUM_CTX` | Ollama 컨텍스트 크기 | 선택 | `8192` |
| `RAG_ANSWER` | 추천 설명 생성 (`0`이면 끔) | 선택 | `1` |
| `VECTOR_SEARCH` | 벡터 검색 사용 (`0`이면 끔) | 선택 | `1` |
| `QDRANT_URL` | Qdrant 주소 | 선택 | `http://127.0.0.1:6333` |
| `QDRANT_COLLECTION` | 색인 이름 | 선택 | `products` |
| `EMBED_MODEL` | 임베딩 모델 | 선택 | `bge-m3` |
| `VECTOR_TOP` | 유사도 정렬에 반영할 상품 수 | 선택 | `200` |
| `NEARBY_RADIUS_KM` | 근처 지역 반경(km) | 선택 | `150` |
| `OPEN_METEO_API_KEY` | Open-Meteo 상업용 키 (무료 API는 비상업적 용도 전용) | 상업적 사용 시 | `<API 키>` |
| `OPEN_METEO_BASE_URL` | 날씨 API 주소 변경 | 선택 | `https://<호스트>/<경로>` |
| `OPEN_METEO_GEOCODING_URL` | 좌표 검색 API 주소 변경 | 선택 | `https://<호스트>/<경로>` |
| `OPEN_METEO_TIMEOUT` | 날씨 API 제한(초) | 선택 | `10` |
| `OPEN_METEO_TTL` | 날씨 캐시 시간(초) | 선택 | `3600` |
| `WEB_HOST` | 웹 바인딩 주소 (인증이 없으므로 외부에 열지 않는다) | 선택 | `127.0.0.1` |
| `WEB_PORT` | 웹 포트 | 선택 | `8000` |
| `WEB_RATE_PER_MIN` | IP당 분당 검색 제한 | 선택 | `20` |
| `MCP_SERVER_CMD` | `web.py`가 실행할 MCP 서버 명령 | 선택 | `python server.py` |
| `LOG_LEVEL` | 로그 수준 | 선택 | `DEBUG` (`INFO`) |

## 실행

### 1. 설치와 DB 준비

```bash
pip install -r requirements.txt
docker compose up -d
docker compose ps    # healthy 확인 (호스트 포트 4406)
docker exec -i py-mcp-mysql mysql -uroot -p<ROOT_PASSWORD> mcp < sql/schema.sql
```

`<ROOT_PASSWORD>`는 `docker-compose.yml`의 설정값이다.

### 2. 읽기 전용 계정 생성

```bash
docker exec -i py-mcp-mysql mysql -uroot -p<ROOT_PASSWORD> <<'SQL'
CREATE USER IF NOT EXISTS 'mcp_reader'@'%' IDENTIFIED BY '<READER_PASSWORD>';
GRANT SELECT ON mcp.product TO 'mcp_reader'@'%';
GRANT SELECT ON mcp.category TO 'mcp_reader'@'%';
GRANT SELECT ON mcp.product_category TO 'mcp_reader'@'%';
GRANT SELECT ON mcp.product_score TO 'mcp_reader'@'%';
GRANT SELECT ON mcp.product_keyword TO 'mcp_reader'@'%';
GRANT SELECT ON mcp.keyword TO 'mcp_reader'@'%';
FLUSH PRIVILEGES;
SQL
```

`.env`의 `MYSQL_USER`, `MYSQL_PASSWORD`에는 이 계정을 설정한다.

### 3. 벡터 색인

Ollama가 실행 중이어야 한다. Qdrant는 `docker compose up -d`로 함께 실행된다.

```bash
ollama pull bge-m3
python build_index.py --category-ids <category_id>   # 일부 지역만
python build_index.py --recreate                     # 전체 다시 색인
```

웹 서버 실행 중에는 전체 색인을 API로도 시작할 수 있다 (이 컴퓨터에서만 호출 가능).

```bash
curl -X POST http://127.0.0.1:8000/api/index -H 'Content-Type: application/json'   # 시작 (실행 중이면 409)
curl http://127.0.0.1:8000/api/index                                               # 진행 상황
```

웹 서버를 끄면 색인도 중단된다. 상품, 카테고리, 키워드가 바뀌면 다시 색인한다.

### 4. 실행

```bash
python web.py                                       # 웹: http://127.0.0.1:8000
mcp dev server.py                                   # MCP Inspector
python recommend.py "오사카 맛집"                     # 추천 검색
python recommend.py "Osaka" --mode keyword          # 지역 이름 검색 (AI 호출 없음)
python weather.py 35.68 139.69                      # 날씨 조회 (위도, 경도, [날짜])
```

Ollama를 쓰려면 `ollama pull llama3.1:8b` 후 `LLM_PROVIDER=ollama`로 설정한다.

Claude Code에 MCP 서버 등록:

```bash
claude mcp add py-mcp -- python /절대경로/server.py
```

### 카테고리 좌표 채우기

```bash
python fill_coordinates.py --all    # sql/fill_coordinates.sql 생성 (DB에는 쓰지 않음)
docker exec -i py-mcp-mysql mysql -uroot -p<ROOT_PASSWORD> mcp < sql/fill_coordinates.sql    # 확인 후 적용
```

## 테스트

```bash
python -m unittest discover -s tests -v                      # DB/LLM/네트워크 불필요
python check_keywords.py --file tests/keywords.txt -v        # 실제 DB/날씨 사용
python check_keywords.py --mode recommend "오사카=오사카" -v   # 추천 모드 (LLM 사용)
python check_keywords.py --url http://127.0.0.1:8000 오사카    # 실행 중인 web.py 점검
```
