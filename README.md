# AI 鏁欏笀鍔╂墜 - FastAPI 鏈嶅姟

鍩轰簬 RAG 鐨勬櫤鑳藉璇濈郴缁燂紝鏀寔鐢ㄦ埛璁よ瘉銆佸杞璇濄€佹枃妗ｆ绱㈢瓑鍔熻兘銆?
## 馃搵 鍔熻兘鐗规€?
- 鉁?鐢ㄦ埛娉ㄥ唽/鐧诲綍/鐧诲嚭
- 鉁?JWT Token 璁よ瘉
- 鉁?娴佸紡瀵硅瘽锛圫SE锛?- 鉁?澶氳疆瀵硅瘽鏀寔
- 鉁?RAG 妫€绱紙鍚戦噺鏁版嵁搴?+ 鍏抽敭璇嶆绱級
- 鉁?瀵硅瘽鍘嗗彶绠＄悊锛堢煭鏈?+ 闀挎湡璁板繂锛?- 鉁?瀵硅瘽褰掓。/缁撴潫
- 鉁?瀵嗙爜淇敼/閲嶇疆
- 鉁?鐢ㄦ埛淇℃伅鏇存柊

## 馃殌 蹇€熷惎鍔?
### 1. 瀹夎渚濊禆

```bash
pip install -r requirements.txt
```

### 2. 閰嶇疆鐜鍙橀噺

鍒涘缓 `.env` 鏂囦欢锛?
```bash
# 搴旂敤閰嶇疆
APP_NAME=AgentTeacher
DEBUG=True
ENVIRONMENT=development
SECRET_KEY=your-secret-key-here

# 鏈嶅姟鍣ㄩ厤缃?HOST=0.0.0.0
PORT=8010

# 鏁版嵁搴撻厤缃?DATABASE_URL=mysql+pymysql://root:password@127.0.0.1:3306/agent?charset=utf8mb4

# Redis 閰嶇疆
REDIS_URL=redis://localhost:6379/0

# JWT / Auth 閰嶇疆
JWT_SECRET=your-jwt-secret-key
JWT_ALGORITHM=HS256
ACCESS_TOKEN_TTL_SECONDS=900
REFRESH_TOKEN_TTL_SECONDS=604800
RETURN_TEMP_PASSWORD=false

# OpenAI/DashScope 閰嶇疆
DASHSCOPE_API_KEY=your-dashscope-api-key
OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v
OPENAI_CHAT_MODEL=qwen3.5-plus
OPENAI_CHAT_TEMPERATURE=0.3

# Chroma 閰嶇疆
CHROMA_HOST=localhost
CHROMA_PORT=8000
CHROMA_COLLECTION_NAME=agent_teacher
CHROMA_TENANT=default_tenant
CHROMA_DATABASE=default_database

# 鍚戦噺鏁版嵁搴撻厤缃?VECTOR_DB_PATH=./chroma_db

```

### 3. 鍒濆鍖栨暟鎹簱

```bash
python -c "from core.database import init_db; init_db()"
```

### 4. 鍚姩鏈嶅姟

```bash
# 寮€鍙戞ā寮忥紙鑷姩閲嶈浇锛?python main.py

# 鐢熶骇妯″紡
uvicorn main:app --host 0.0.0.0 --port 8010 --workers 4
```

## 馃摗 API 鎺ュ彛鏂囨。

### 鍋ュ悍妫€鏌?
```
GET /health
```

### 鐢ㄦ埛璁よ瘉

| 鎺ュ彛 | 鏂规硶 | 璇存槑 |
|------|------|------|
| `/api/auth/register` | POST | 鐢ㄦ埛娉ㄥ唽 |
| `/api/auth/login` | POST | 鐢ㄦ埛鐧诲綍 |
| `/api/auth/logout` | POST | 鐢ㄦ埛鐧诲嚭 |
| `/api/auth/verify` | POST | 楠岃瘉 Token |
| `/api/auth/change-password` | POST | 淇敼瀵嗙爜 |
| `/api/auth/reset-password` | POST | 閲嶇疆瀵嗙爜 |
| `/api/auth/update-profile` | POST | 鏇存柊鐢ㄦ埛淇℃伅 |

### 瀵硅瘽鎺ュ彛

| 鎺ュ彛 | 鏂规硶 | 璇存槑 |
|------|------|------|
| `/chat` | POST | 娴佸紡瀵硅瘽锛堟帹鑽愶級 |
| `/chat/stream` | POST | 绠€鍗曞璇濓紙涓嶄娇鐢?RAG锛?|
| `/conversations/end` | POST | 缁撴潫瀵硅瘽 |
| `/conversation/archive` | POST | 褰掓。瀵硅瘽 |

## 馃摑 浣跨敤绀轰緥

### 1. 鐢ㄦ埛娉ㄥ唽

```bash
curl -X POST http://localhost:8010/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "account": "testuser",
    "email": "test@example.com",
    "password": "password123",
    "name": "娴嬭瘯鐢ㄦ埛"
  }'
```

### 2. 鐢ㄦ埛鐧诲綍

```bash
curl -X POST http://localhost:8010/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "account": "testuser",
    "password": "password123"
  }'
```

### 3. 娴佸紡瀵硅瘽

```bash
curl -X POST http://localhost:8010/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "浣犲ソ锛岃浠嬬粛涓€涓嬩綘鑷繁",
    "user_id": 1,
    "conversation_id": null
  }'
```

### 4. 澶氳疆瀵硅瘽

```bash
# 绗竴杞璇?curl -X POST http://localhost:8010/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "浠€涔堟槸浜哄伐鏅鸿兘锛?,
    "user_id": 1
  }'

# 淇濆瓨杩斿洖鐨?conversation_id锛岀户缁璇?curl -X POST http://localhost:8010/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "瀹冩湁鍝簺搴旂敤锛?,
    "user_id": 1,
    "conversation_id": 123
  }'
```

## 馃敡 寮€鍙戝缓璁?
### 1. 鏁版嵁搴撹縼绉?
浣跨敤 Alembic 杩涜鏁版嵁搴撶増鏈鐞嗭細

```bash
pip install alembic
alembic init alembic
alembic revision --autogenerate -m "Initial migration"
alembic upgrade head
```

### 2. 鏃ュ織閰嶇疆

鍦?`main.py` 涓坊鍔犳棩蹇楅厤缃細

```python
import logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
```

### 3. 鐩戞帶鎸囨爣

娣诲姞 Prometheus 鎴?StatsD 鐩戞帶锛?
```python
from prometheus_fastapi_instrumentator import Instrumentator

Instrumentator().instrument(app).expose(app)
```

## 馃惓 Docker 閮ㄧ讲

鍒涘缓 `Dockerfile`锛?
```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8010

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8010"]
```

鍒涘缓 `docker-compose.yml`锛?
```yaml
version: '3.8'

services:
  app:
    build: .
    ports:
      - "8010:8010"
    environment:
      - DATABASE_URL=mysql+pymysql://root:password@mysql:3306/agent
      - REDIS_HOST=redis
      - DASHSCOPE_API_KEY=${DASHSCOPE_API_KEY}
    depends_on:
      - mysql
      - redis

  mysql:
    image: mysql:8.0
    environment:
      MYSQL_ROOT_PASSWORD: password
      MYSQL_DATABASE: agent
    volumes:
      - mysql_data:/var/lib/mysql

  redis:
    image: redis:7-alpine
    volumes:
      - redis_data:/data

volumes:
  mysql_data:
  redis_data:
```

## 馃搳 鎬ц兘浼樺寲

### 1. 鏁版嵁搴撹繛鎺ユ睜

宸插湪 `core/database.py` 涓厤缃細
- pool_size=10
- max_overflow=20
- pool_recycle=3600

### 2. Redis 缂撳瓨

宸插惎鐢?Redis 缂撳瓨锛?鍒嗛挓杩囨湡
- 鍑忓皯鍚戦噺鏁版嵁搴撴煡璇?- 鎻愬崌鍝嶅簲閫熷害

### 3. 寮傛澶勭悊

- 鍚戦噺鏁版嵁搴撲繚瀛樹娇鐢ㄥ紓姝?- 涓嶉樆濉炵敤鎴峰搷搴?
## 馃敀 瀹夊叏寤鸿

1. **HTTPS** - 鐢熶骇鐜蹇呴』浣跨敤 HTTPS
2. **CORS** - 宸查厤缃?CORS 涓棿浠?3. **杈撳叆楠岃瘉** - 浣跨敤 Pydantic 杩涜鏁版嵁楠岃瘉
4. **SQL 娉ㄥ叆闃叉姢** - 浣跨敤 SQLAlchemy ORM
5. **瀵嗙爜鍔犲瘑** - SHA256 + salt
6. **JWT 杩囨湡** - 24灏忔椂杩囨湡鏃堕棿

## 馃摓 鏁呴殰鎺掓煡

### 闂锛氭暟鎹簱杩炴帴澶辫触

```bash
# 妫€鏌?MySQL 鏄惁杩愯
mysql -u root -p

# 妫€鏌ョ鍙ｆ槸鍚﹀紑鏀?netstat -an | grep 3306
```

### 闂锛歊edis 杩炴帴澶辫触

```bash
# 妫€鏌?Redis 鏄惁杩愯
redis-cli ping

# 妫€鏌ョ鍙?netstat -an | grep 6379
```

### 闂锛氬悜閲忔暟鎹簱鍒濆鍖栧け璐?
```bash
# 妫€鏌?Chroma 鐩綍鏉冮檺
ls -la ./chroma_db

# 娓呯悊骞堕噸鏂板垵濮嬪寲
rm -rf ./chroma_db
```

## 馃摓 鑱旂郴鏂瑰紡

- 椤圭洰鍦板潃锛歨ttps://github.com/your-repo
- 闂鍙嶉锛歨ttps://github.com/your-repo/issues
- 鏂囨。锛歨ttps://github.com/your-repo/wiki

## 馃搫 璁稿彲璇?
MIT License


