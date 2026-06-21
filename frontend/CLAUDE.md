# 前端服务启动说明

## 路径

```
C:\GraphRAG-Agent\frontend\
```

## 首次初始化（仅需执行一次）

```bash
cd C:\GraphRAG-Agent\frontend
npm install
```

## 启动开发服务器

```bash
cd C:\GraphRAG-Agent\frontend
npm run dev
```

服务启动后访问：http://localhost:3000

## 其他命令

```bash
npm run build    # 生产构建，输出到 dist/
npm run preview  # 预览生产构建
```

## 技术栈

- React 18 + React Router v6
- Vite（开发服务器 + 构建工具）
- Tailwind CSS
- vis-network（知识图谱可视化）

## 代理配置

前端通过 Vite 代理转发 API 请求：

| 前缀 | 转发到 |
|---|---|
| `/api/v1` | `http://localhost:8000`（FastAPI 后端） |
| `/api/jobs` | `http://localhost:5000`（Flask 旧服务） |

启动前端前请确保后端服务已运行在对应端口。
