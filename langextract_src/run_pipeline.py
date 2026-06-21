"""LangExtract MVP pipeline: DeepSeek (via OpenAI Provider) end-to-end test.

Per docs/Langextract-spec.md:
  - Input: a plain Python string (simulated text), no document parsing needed.
  - Model: DeepSeek's OpenAI-compatible Chat Completions API, accessed through
    LangExtract's built-in `OpenAILanguageModel` provider (spec section 2.2/2.3).
  - Output: `AnnotatedDocument` -> persisted as JSONL (spec section 3.3) +
    an interactive HTML visualization (spec section 3.5).

Important routing note (spec section 2.2): model IDs starting with "deepseek"
match the *Ollama* provider's regex patterns (`^deepseek`), not OpenAI's
(`^gpt-4`/`^gpt-5`). To force the OpenAI-compatible client instead of trying
to reach a local Ollama daemon, the provider is selected *explicitly* via
`factory.ModelConfig(provider="openai", ...)` rather than relying on
`model_id`-based auto-routing.

Schema-constraints note: DeepSeek's JSON Output mode documents support for
`response_format={"type": "json_object"}` only (not OpenAI's newer strict
`json_schema` structured-output mode that LangExtract's OpenAI schema
adapter would otherwise request). `use_schema_constraints=False` is passed
to stay on the documented-compatible `json_object` path.

Run with:  python run_pipeline.py
"""

from __future__ import annotations

import datetime
import os
import pathlib
import sys

import langextract as lx
from langextract import factory
from langextract.core import tokenizer as tokenizer_lib
from dotenv import load_dotenv

# Windows consoles often default to the legacy GBK/cp936 codepage, which
# cannot encode some characters this script prints (emoji, certain CJK
# punctuation). Force UTF-8 on stdout/stderr so output never crashes
# regardless of which terminal/codepage invoked this script.
if sys.platform == "win32":
  sys.stdout.reconfigure(encoding="utf-8", errors="replace")
  sys.stderr.reconfigure(encoding="utf-8", errors="replace")

load_dotenv()

BASE_DIR = pathlib.Path(__file__).parent.resolve()

# ---------------------------------------------------------------------------
# 1. Few-shot example (guides the model; extraction_text values below are
#    verified exact substrings of `EXAMPLE_TEXT`, per spec section 1.3).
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
                extraction_class="organization",
                extraction_text="特斯拉",
                attributes={"role": "投资方"},
            ),
            lx.data.Extraction(
                extraction_class="organization",
                extraction_text="松下",
                attributes={"role": "合作方"},
            ),
            lx.data.Extraction(
                extraction_class="person",
                extraction_text="埃隆·马斯克",
                attributes={"title": "首席执行官"},
            ),
            lx.data.Extraction(
                extraction_class="amount",
                extraction_text="50亿美元",
                attributes={"currency": "美元"},
            ),
            lx.data.Extraction(
                extraction_class="relationship",
                extraction_text="建立了合资工厂",
                attributes={"type": "合资合作"},
            ),
        ],
    )
]

PROMPT_DESCRIPTION = (
    "从文本中抽取组织机构(organization)、人物(person)、金额(amount)、"
    "合作关系(relationship)四类信息。必须使用原文中的精确文本，不要改写、"
    "不要遗漏、不要重叠。为每个抽取结果补充有意义的属性(attributes)。"
)

# ---------------------------------------------------------------------------
# 2. Simulated test input (requirement #2: "自行构造模拟文本数据").
#    Deliberately different from the few-shot example above.
# ---------------------------------------------------------------------------
SIMULATED_TEXT = (
    "近日，OpenAI与Anthropic在旧金山签署了一项总额为2亿美元的人工智能安全合作协议，"
    "双方首席执行官萨姆·奥特曼与达里奥·阿莫迪出席了签约仪式，"
    "并宣布将共同建立联合研究实验室。"
)


def build_model_config() -> factory.ModelConfig:
  """Builds a ModelConfig that forces routing to OpenAILanguageModel.

  See module docstring for why `provider="openai"` must be explicit.
  """
  api_key = os.getenv("DEEPSEEK_API_KEY")
  if not api_key:
    raise RuntimeError(
        "DEEPSEEK_API_KEY is not set. Put it in langextract_src/.env."
    )
  base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
  model_id = os.getenv("DEEPSEEK_MODEL_ID", "deepseek-chat")

  return factory.ModelConfig(
      model_id=model_id,
      provider="openai",  # explicit override, see module docstring
      provider_kwargs={
          "api_key": api_key,
          "base_url": base_url,
      },
  )


def main() -> int:
  config = build_model_config()
  print(f"Model: {config.model_id} via provider={config.provider!r} "
        f"base_url={config.provider_kwargs['base_url']}")

  print("\nInput text (simulated):")
  print(f"  {SIMULATED_TEXT}")

  print("\nCalling DeepSeek (OpenAI-compatible Chat Completions API)...")
  result = lx.extract(
      text_or_documents=SIMULATED_TEXT,
      prompt_description=PROMPT_DESCRIPTION,
      examples=EXAMPLES,
      config=config,
      use_schema_constraints=False,  # see module docstring
      show_progress=False,
      # The default RegexTokenizer merges runs of CJK characters into a
      # single token (its word pattern doesn't treat Han-script boundaries
      # specially), which breaks char-level grounding for Chinese text.
      # UnicodeTokenizer fragments CJK text per character, fixing alignment.
      tokenizer=tokenizer_lib.UnicodeTokenizer(),
  )

  print(f"\nReceived {len(result.extractions or [])} extraction(s):\n")
  for e in result.extractions or []:
    grounded = "✅ grounded" if e.char_interval else "⚠️ NOT grounded (not found in source text)"
    print(f"  [{e.extraction_class}] {e.extraction_text!r}")
    print(f"      attributes: {e.attributes}")
    print(f"      char_interval: {e.char_interval}  alignment: {e.alignment_status}  {grounded}")

  # Persist per spec section 3.3 (JSONL).
  output_dir = BASE_DIR / "output" / datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
  output_dir.mkdir(parents=True, exist_ok=True)
  lx.io.save_annotated_documents(
      [result], output_dir=str(output_dir), output_name="extraction_results.jsonl",
      show_progress=False,
  )
  print(f"\nSaved JSONL to: {output_dir / 'extraction_results.jsonl'}")

  # Persist an HTML visualization per spec section 3.5.
  html_content = lx.visualize(str(output_dir / "extraction_results.jsonl"))
  html_path = output_dir / "visualization.html"
  html_path.write_text(
      html_content.data if hasattr(html_content, "data") else html_content,
      encoding="utf-8",
  )
  print(f"Saved visualization to: {html_path}")

  grounded_count = sum(1 for e in (result.extractions or []) if e.char_interval)
  total = len(result.extractions or [])
  print(f"\nSummary: {grounded_count}/{total} extractions grounded in source text.")
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
