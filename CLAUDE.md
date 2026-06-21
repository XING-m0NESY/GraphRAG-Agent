# CLAUDE.md

## 项目结构

- 前端代码统一放在 `frontend/` 目录下
- 后端代码统一放在 `backend/` 目录下

## 后端环境变量

所有外部配置（API Key、Base URL 等）统一写入 `backend/.env`，禁止提交到 Git。

`.gitignore` 中必须包含：
```
.env
```

## 后端虚拟环境

后端服务必须使用 `uv` 创建独立虚拟环境：

```bash
cd backend
uv venv .venv
uv pip install -r requirements.txt
```

运行时使用 `.venv` 中的解释器，不得使用系统/全局 Python。
