# MinerU MVP 测试

基于 [`docs/mineru-api-spec.md`](../docs/mineru-api-spec.md) 规范，验证「本地 PDF → MinerU 云端 API 解析 → 结果落地本地」的最小可运行链路。

调用方式采用规范文档 2.1 节中的**批量上传流程**（而不是单文件 `url` 接口），原因是本地文件没有公网可下载地址，必须先申请预签名上传 URL 再 PUT 本地文件字节，这是"本地文件输入"在云端 API 下唯一正确的路径。

## 目录结构

```
mineru_mvp/
├── .env                          # 配置：API 地址 / Token / 解析参数（含真实密钥，勿提交版本库）
├── .gitignore                    # 忽略 .env 与 output/
├── requirements.txt              # requests, python-dotenv
├── mineru_client.py              # API 封装：申请上传URL / 上传 / 轮询 / 下载
├── run_pipeline.py                # 主入口：串联完整 Pipeline
├── sample_data/
│   ├── create_sample_pdf.py      # 无第三方依赖，手工组装合法 PDF 二进制
│   └── sample.pdf                # 已生成的示例 PDF（含标题/正文/数值，用于验证抽取效果）
└── output/
    └── <YYYYMMDD_HHMMSS>/         # 每次运行的产物目录（自动生成，已加入 .gitignore）
        ├── 01_apply_upload_url.json   # 申请上传URL接口的原始响应（batch_id/upload_url）
        ├── 02_final_result.json      # 轮询到的最终状态（state/full_zip_url/err_msg）
        ├── result.zip                 # MinerU 返回的解析结果压缩包（原样保存）
        └── extracted/                 # result.zip 解压后的内容
            ├── full.md
            ├── *_content_list.json
            ├── *_content_list_v2.json
            ├── *_model.json
            ├── layout.json             # 即规范文档中的中间结果（API 命名为 layout.json）
            └── *_origin.pdf            # 原始 PDF 回传件（vlm 后端产出）
```

## 前置条件

- Python 3.10+
- 可正常访问公网（需访问 `mineru.net` 及结果 CDN `cdn-mineru.openxlab.org.cn`）
- 一个 MinerU API Token（已在 `.env` 中预填，过期/失效需去 mineru.net「个人中心 → API 管理」重新创建）

## 运行步骤

```powershell
cd C:\GraphRAG-Agent\mineru_mvp

# 1. 安装依赖
pip install -r requirements.txt

# 2.（可选）单独重新生成示例 PDF，不带任何依赖
python sample_data/create_sample_pdf.py

# 3. 运行完整 Pipeline：本地 PDF -> 上传 -> 解析 -> 轮询 -> 下载 -> 落地 -> 摘要打印
python run_pipeline.py
```

`run_pipeline.py` 内部按顺序执行：

1. 确认本地示例 PDF 存在（不存在则自动生成）。
2. `POST /api/v4/file-urls/batch` 申请预签名上传 URL，得到 `batch_id`。
3. `PUT` 本地 PDF 字节到该 URL。
4. 轮询 `GET /api/v4/extract-results/batch/{batch_id}`，每 `MINERU_POLL_INTERVAL_SECONDS`（默认 5 秒）打印一次 `state`，直到 `done` 或 `failed`。
5. `state=done` 后下载 `full_zip_url` 并解压到 `output/<时间戳>/extracted/`。
6. 打印输出文件清单 + `full.md` 前 500 字符预览 + `content_list.json` 按 `type` 的元素计数，作为快速验收。

## 预期执行结果

本文档随附的代码已经**实际跑通一次**（非模拟），真实调用结果如下（节选自终端输出）：

```
[4/6] Polling for parsing result (interval=5.0s, timeout=600.0s)...
      state=waiting-file progress={}
      state=done progress={}

[5/6] Downloading result archive from: https://cdn-mineru.openxlab.org.cn/pdf/.../xxx.zip
      saved to: ...\output\20260616_140448\result.zip
      extracted to: ...\output\20260616_140448\extracted

--- Output file listing ---
  xxx_content_list.json
  xxx_content_list_v2.json
  xxx_model.json
  xxx_origin.pdf
  full.md
  layout.json

--- full.md preview (first 500 chars) ---
# MinerU MVP Test Document
Purpose: sample PDF used to validate the MinerU cloud API pipeline.
Section 1. Revenue Summary
Total Revenue 2024: 1234567 USD
Quarterly Breakdown: Q1=100 Q2=200 Q3=300 Q4=400
...

--- xxx_content_list.json summary ---
  total elements: 8
  type='text': 8

Done. All artifacts saved under: ...\output\20260616_140448
```

正常情况下你重新运行会看到：

- `state` 先是 `waiting-file`（文件刚上传，任务还没排队/解析完成），随后变为 `running`（如果文件较大，会附带 `extract_progress.extracted_pages/total_pages`），最终 `done`。
- `content_list.json` 中能看到示例 PDF 里的标题、两段说明文字、以及 `Total Revenue 2024: 1234567 USD` / `Q1=100 Q2=200 Q3=300 Q4=400` 这两行数值文本被原样识别出来——这是验证"后续可在 `text` 元素上做精准数值提取"的关键检查点。
- 因为示例 PDF 全部是纯文本（没有真正的表格/图片），`content_list.json` 里所有元素的 `type` 都是 `text`；若改用包含真实表格的 PDF 测试，会额外看到 `type="table"` 且带 `table_body`（HTML）字段的元素，可参照 `docs/mineru-api-spec.md` 第 2.4/3 节解读。

## 失败排查

- 任何一步报错都会抛出 `mineru_client.MinerUAPIError`，附带 MinerU 返回的 `code`/`msg`/`trace_id`，可直接对照 `docs/mineru-api-spec.md` 第 4.6 节的错误码表（如 `A0211` Token 过期、`-60005` 文件超 200MB 等）定位原因。
- 若卡在 `state=running` 超过 `MINERU_POLL_TIMEOUT_SECONDS`（默认 600 秒）会抛超时异常，可在 `.env` 调大该值，或检查 mineru.net 服务状态。
- 每次运行的中间响应都落盘在 `output/<时间戳>/01_apply_upload_url.json` 与 `02_final_result.json`，排障时优先看这两个文件里的原始字段。

## 安全提示

`.env` 中包含真实可用的 API Token，已通过 `.gitignore` 排除版本控制；若该文件夹之后被纳入 Git 仓库或分享给他人，请先确认 Token 已轮换/移除。
