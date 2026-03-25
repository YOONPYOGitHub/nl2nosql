[![English](https://img.shields.io/badge/Language-English-red)](README.md) [![한국어](https://img.shields.io/badge/Language-한국어-blue)](README.ko.md)

# NL2NoSQL Module

**Async class-based module for converting natural language to MongoDB queries**  
Azure OpenAI Tool Calling + Multi-Perspective Reflection System

---

## Key Features

- **Async Processing** — High-performance async pipeline based on `asyncio` + `motor`
- **Entra ID Auth** — Azure OpenAI access via `DefaultAzureCredential` (no API Key)
- **5-Stage Pipeline** — Schema loading → LLM → Tool execution → Reflection → Re-execution
- **Multi-Perspective Reflection** — Automatic quality evaluation from 4 perspectives + Self-Refine
- **Graceful Degradation** — Automatically suggests alternative products for impossible requests
- **Security** — Projection whitelist, field alias resolution, limit clamping

---

## Architecture

<p align="center">
  <img src="../docs/architecture.svg" alt="Architecture" width="780"/>
</p>

### Module Structure

```
module/
├── nl2nosql_module/        # Core package
│   ├── config.py           # Configuration (AppConfig, ConfigManager)
│   ├── processor.py        # Main processing engine (NL2NoSQLProcessor)
│   ├── reflector.py        # Reflection system (NL2NoSQLReflector)
│   ├── schema.py           # Schema metadata management (SchemaManager)
│   ├── tools.py            # Tool registry (ToolRegistry)
│   ├── utils.py            # Query utilities (QueryUtils)
│   └── exceptions.py       # Custom exceptions
├── evaluation/             # Evaluation system (answer similarity, query similarity, etc.)
└── test_nl2nosql.py        # Integration tests (7 scenarios)
```

### Class Responsibilities

| Class | File | Role |
|-------|------|------|
| `ConfigManager` | config.py | `.env` loading, `AppConfig` creation, env var validation |
| `SchemaManager` | schema.py | Field aliases, sample documents, TTL cache (300s), schema CRUD |
| `ToolRegistry` | tools.py | `search_products`, `get_product_stats` registration/execution |
| `NL2NoSQLProcessor` | processor.py | 5-stage pipeline orchestration, final answer generation |
| `NL2NoSQLReflector` | reflector.py | Multi-Perspective evaluation, Self-Refine, alternative suggestions |
| `QueryUtils` | utils.py | Alias resolution, projection whitelist, sort conversion, aggregation pipeline |

---

## Processing Pipeline

<p align="center">
  <img src="../docs/pipeline.svg" alt="Pipeline" width="620"/>
</p>

### Stage 1 — Schema Loading

`SchemaManager` loads metadata from the `schema_registry` collection.

- **Field Aliases**: "배터리" → `spec.기본 사양.배터리 용량` (316 mappings)
- **Sample Documents**: 3 real documents per product category (TTL cache 300s)
- **System Prompt**: Dynamically generated from schema + sample documents

### Stage 2 — LLM Processing (gpt-5.3-chat)

Analyzes user questions and generates MongoDB queries via Tool Calling.

- `tool_choice="required"` — Always invokes tools (product chatbot specialization)
- Includes real data structures per product category in the system prompt
- Brand policy ensures only Samsung products are recommended

### Stage 3 — Tool Execution

Safely executes generated queries.

- **Alias Resolution**: Converts LLM-generated field names to actual MongoDB paths
- **Projection Whitelist**: Only returns allowed fields (`allowed_projection`)
- **Sort Conversion**: `[["field", "desc"]]` → PyMongo sort tuples
- **Limit Clamping**: Maximum 100 results

### Stage 4 — Reflection (gpt-5-mini)

Evaluates tool call quality from 4 perspectives.

| Perspective | Evaluation |
|-------------|-----------|
| **Intent Alignment** | Does the query match the user's intent? |
| **Parameter Correctness** | Are field names, values, and operators accurate? |
| **Logic Consistency** | Are there logical contradictions or impossible combinations? |
| **Result Validity** | Do the returned results actually match the intent? |

**Average score ≥ 0.85** → Pass → Generate final answer  
**Average score < 0.85** → Trigger Self-Refine

> During evaluation, real data structures (sample_docs) per product category and sample returned items are provided,  
> enabling detection of semantic errors like "battery for refrigerators".

### Stage 5 — Re-execution (Conditional)

Executes one of 3 strategies based on Self-Refine results:

| Strategy | Condition | Action |
|----------|-----------|--------|
| **Refine** | Minor query errors | Re-execute with corrected query |
| **Alternative** | Impossible request | Search alternative products + explanation |
| **Fallback** | Cannot improve | Keep original results |

---

## Installation

```bash
cd module

# uv (recommended)
uv sync

# pip
pip install -e .

# With dev dependencies
pip install -e ".[dev]"
```

---

## Usage

### Basic Usage

```python
import asyncio
from dotenv import load_dotenv
from nl2nosql_module import ConfigManager, NL2NoSQLProcessor

load_dotenv()

async def main():
    config = ConfigManager().load_config()
    
    async with NL2NoSQLProcessor(config) as processor:
        result = await processor.process_question(
            "평점이 높은 냉장고 추천해줘",
            verbose=True
        )
        print(result["final_answer"])

asyncio.run(main())
```

### Checking Reflection

```python
result = await processor.process_question("배터리 수명이 긴 냉장고", verbose=True)

for stage in result.get("stages", []):
    if stage.get("stage") == "reflection" and stage.get("reflection_triggered"):
        print(f"Quality Score: {stage['quality_score']:.3f}")
        print(f"Action: {stage['action']}")
        print(f"Message: {stage.get('user_message', '')}")
```

### Running Tests

```bash
# 7-scenario integration test
python test_nl2nosql.py
```

Test scenarios:

| # | Question | Expected Behavior |
|---|---------|-------------------|
| 1 | Show top-rated washing machines | Normal search |
| 2 | White refrigerators | Normal search |
| 3 | AC with efficiency grade 1 + rating 4.0+ | Complex filter |
| 4 | Good value-for-money refrigerator with decent ratings | Ambiguous → interpretation |
| 5 | Cheap TV with premium features | Conflicting conditions → interpretation |
| 6 | Refrigerator with long battery life and wireless charging | Impossible → Reflection → alternative |
| 7 | Vacuum cleaner with refrigeration feature | Impossible → Reflection → alternative |

---

<a id="environment-variables"></a>
## Environment Variables

```env
# Azure OpenAI (Entra ID auth — no API Key required)
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
AZURE_OPENAI_API_VERSION=2024-12-01-preview
AZURE_OPENAI_DEPLOYMENT=gpt-5.3-chat
AZURE_OPENAI_REFLECTION_DEPLOYMENT=gpt-5-mini

# Reflection
REFLECTION_QUALITY_THRESHOLD=0.85

# MongoDB / Cosmos DB for MongoDB
MONGODB_URI=mongodb+srv://...
MONGO_DB=company
PRODUCTS_COLL=products
SCHEMA_REG_COLL=schema_registry

# Optional
DEBUG=false
MAX_RETRIES=3
TIMEOUT=30
SAMPLE_VALUES_TTL=300
```

---

## Dependencies

**Core:**
- `openai` ≥ 1.0.0
- `motor` ≥ 3.0.0
- `pymongo` ≥ 4.0.0
- `python-dotenv` ≥ 1.0.0
- `azure-identity` (Entra ID auth)

**Optional:**
- `[dev]` — pytest, black, flake8, mypy
- `[test]` — pytest-asyncio, pytest-mock, pytest-cov
- `[eval]` — aiohttp (evaluation system)

---

## Schema Metadata

Metadata structure stored in the `schema_registry` collection:

| Field | Purpose |
|-------|---------|
| `field_aliases` | Natural language → MongoDB field path mappings (316) |
| `allowed_projection` | Whitelist of fields allowed in responses |
| `intent_hints` | Keywords that trigger tool calls |
| `top_level_fields` | Top-level field list |
| `recommended_indexes` | Recommended index definitions |

> `sample_values` are not stored in DB. `SchemaManager` dynamically generates them per product category and caches with TTL.

---

## Evaluation System

A separate evaluation framework is available in the `evaluation/` directory:

| File | Role |
|------|------|
| `evaluator.py` | Evaluation orchestrator |
| `answer_similarity.py` | LLM-based answer similarity evaluation |
| `query_similarity.py` | Generated query similarity evaluation |
| `goods_id_evaluator.py` | Retrieved product ID accuracy |
| `metrics.py` | Evaluation metrics calculation |
| `reporter.py` | Evaluation report generation |
| `evaluation_questions.csv` | Evaluation question dataset |
