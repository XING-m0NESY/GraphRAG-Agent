"""Shared LangExtract configuration/extraction logic for BridgePipeline.

Extracted out of run_pipeline.py so the CLI entrypoint and webapp/app.py
call the exact same model config, few-shot schema, and extraction wrapper --
there must be no behavioral drift between "run via CLI" and "run via the
web tool" (see docs/bridge-pipeline-specification-v1.0.md).

The three mandatory `lx.extract()` parameters documented in
docs/langextract-spec-v1.0.md §4/5 (explicit OpenAI provider routing,
`use_schema_constraints=False`, `UnicodeTokenizer`) live in `extract_documents()`
below -- callers never need to (and should not) repeat them.
"""

from __future__ import annotations

import os

import langextract as lx
from langextract import factory
from langextract.core import tokenizer as tokenizer_lib

# ---------------------------------------------------------------------------
# Knowledge-graph extraction schema: "entity" -> node, "relationship" -> edge
# (with explicit head/tail attributes -- see kg_builder.py module docstring
# for why this convention exists instead of relying on LangExtract's
# group_index).
# ---------------------------------------------------------------------------
EXAMPLE_TEXT = (
    "特斯拉与松下在内华达州建立了合资工厂，"
    "特斯拉首席执行官埃隆·马斯克在发布会上宣布双方将投资50亿美元。"
)

EXAMPLES = [
    lx.data.ExampleData(
        text=EXAMPLE_TEXT,
        extractions=[
            lx.data.Extraction(
                extraction_class="entity",
                extraction_text="特斯拉",
                attributes={"entity_type": "Organization"},
            ),
            lx.data.Extraction(
                extraction_class="entity",
                extraction_text="松下",
                attributes={"entity_type": "Organization"},
            ),
            lx.data.Extraction(
                extraction_class="entity",
                extraction_text="埃隆·马斯克",
                attributes={"entity_type": "Person"},
            ),
            lx.data.Extraction(
                extraction_class="entity",
                extraction_text="50亿美元",
                attributes={"entity_type": "Amount"},
            ),
            lx.data.Extraction(
                extraction_class="relationship",
                extraction_text="建立了合资工厂",
                attributes={"type": "合资合作", "head": "特斯拉", "tail": "松下"},
            ),
            lx.data.Extraction(
                extraction_class="relationship",
                extraction_text="特斯拉首席执行官埃隆·马斯克",
                attributes={"type": "任职于", "head": "埃隆·马斯克", "tail": "特斯拉"},
            ),
            lx.data.Extraction(
                extraction_class="relationship",
                extraction_text="投资50亿美元",
                attributes={"type": "投资金额", "head": "特斯拉", "tail": "50亿美元"},
            ),
        ],
    )
]

PROMPT_DESCRIPTION = (
    "从文本中抽取实体(entity)和关系(relationship)两类信息，用于构建知识图谱。\n"
    "entity: 必须提供 attributes.entity_type，取值如 Person/Organization/Location/"
    "Amount/Date/Misc。\n"
    "relationship: 必须提供 attributes.type（关系类型）、attributes.head（关系起始"
    "实体的原文文本）、attributes.tail（关系指向实体的原文文本）；head/tail 的取值"
    "必须与某个已被抽取为 entity 的原文用词完全一致。\n"
    "必须使用原文中的精确文本，不要改写、不要遗漏、不要重叠。"
)


def build_model_config() -> factory.ModelConfig:
  """Builds a ModelConfig that forces routing to OpenAILanguageModel.

  See docs/langextract-spec-v1.0.md §3.2/5: "deepseek-chat" would otherwise
  match the Ollama provider's `^deepseek` pattern.
  """
  api_key = os.getenv("DEEPSEEK_API_KEY")
  if not api_key:
    raise RuntimeError("DEEPSEEK_API_KEY is not set. Put it in kg_pipeline/.env.")
  base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
  model_id = os.getenv("DEEPSEEK_MODEL_ID", "deepseek-chat")

  return factory.ModelConfig(
      model_id=model_id,
      provider="openai",
      provider_kwargs={"api_key": api_key, "base_url": base_url},
  )


def extract_documents(
    documents: list[lx.data.Document],
    config: factory.ModelConfig,
):
  """Runs grounded entity/relationship extraction over `documents`.

  Wraps `lx.extract()` with the three parameters every BridgePipeline caller
  (CLI or web) must use -- never call `lx.extract()` directly elsewhere for
  this component.

  Args:
    documents: One or more `lx.data.Document`s (e.g. one per MinerU page).
    config: From `build_model_config()`.

  Returns:
    `AnnotatedDocument` if `documents` has exactly one element (matches
    `lx.extract`'s own single-input behavior), else `list[AnnotatedDocument]`.
  """
  return lx.extract(
      text_or_documents=documents,
      prompt_description=PROMPT_DESCRIPTION,
      examples=EXAMPLES,
      config=config,
      use_schema_constraints=False,  # docs/langextract-spec-v1.0.md §4.3
      tokenizer=tokenizer_lib.UnicodeTokenizer(),  # §4.4 (CJK grounding)
      show_progress=False,
  )
