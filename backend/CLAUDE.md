# 后端服务启动说明

## 路径

```
C:\GraphRAG-Agent\backend\
```

## 首次初始化（仅需执行一次）

```powershell
cd C:\GraphRAG-Agent\backend
uv venv .venv
uv pip install -r requirements.txt
copy .env.example .env   # 然后填入真实的 API Key
```

## 启动服务

```powershell
cd C:\GraphRAG-Agent\backend
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

服务启动后访问：
- API 文档：http://localhost:8000/docs
- 健康检查：http://localhost:8000/api/v1/system/health

## 运行接口测试

```powershell
cd C:\GraphRAG-Agent\backend
.venv\Scripts\python.exe tests\run_tests.py
```

## 环境变量（backend/.env）

| 变量 | 说明 |
|---|---|
| `API_KEY` | 后端鉴权 Key，请求时携带 `Authorization: Bearer <API_KEY>` |
| `DEEPSEEK_API_KEY` | DeepSeek API Key（问答功能必填） |
| `MINERU_API_TOKEN` | MinerU Cloud API Token（PDF 解析必填） |

## 注意

- 必须在 `backend/` 目录下运行，不要在项目根目录执行
- 虚拟环境解释器路径：`backend/.venv/Scripts/python.exe`
- `.env` 文件已加入 `.gitignore`，不会提交到 Git
