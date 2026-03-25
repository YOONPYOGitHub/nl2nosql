[![English](https://img.shields.io/badge/Language-English-red)](README.md) [![한국어](https://img.shields.io/badge/Language-한국어-blue)](README.ko.md)

# NL2NoSQL — Natural Language → MongoDB Query

A project that converts natural language questions into MongoDB queries using Azure OpenAI Tool Calling.  
Targets a Samsung product catalog (Cosmos DB for MongoDB) and includes a **Reflection-based automatic quality verification** system.

<p align="center">
  <img src="docs/architecture.svg" alt="System Architecture" width="800"/>
</p>

---

## Why NoSQL?

16 product categories (smartphones, refrigerators, TVs, vacuums, etc.) each have unique spec structures.
In RDB, putting all specs in one table causes massive NULLs, while splitting into per-category tables makes JOINs complex.

| Aspect | NL2SQL (RDB) | NL2NoSQL (MongoDB) |
|--------|-------------|-------------------|
| **Schema** | Fixed table schema | Flexible document schema |
| **Spec Storage** | Requires table JOINs | Nested in a single document |
| **Spec Diversity** | ALTER TABLE needed | Fields freely added |
| **Query Complexity** | Multiple JOINs | Single collection query |
| **LLM Token Efficiency** | Multi-table schema | Single document structure |
| **Quality Verification** | None or simple | 4-perspective auto evaluation |
| **Error Recovery** | Returns error | Self-Refine + alternatives |
| **Schema Change Response** | Code changes needed | TTL cache auto-refresh |

```json
// NoSQL: Nested spec structure per product category
{
  "product_category": ["생활가전", "냉장고", "비스포크"],
  "spec": {
    "기본 사양": {"에너지 소비효율 등급": "1등급", "도어 개수": "4"},
    "스마트 기능": {"WiFi": "지원", "SmartThings": "지원"}
  }
}
```

---

## Project Structure

```
nl2nosql/
├── NL2NoSQL.ipynb          # Notebook demo (sync, single file)
├── module/                 # Production module (async, class-based)
│   ├── nl2nosql_module/    # Core package
│   ├── evaluation/         # Evaluation system
│   └── test_nl2nosql.py    # Integration tests
├── scripts/                # DB setup & schema management
│   ├── setup_mongodb.py    # Full DB initial setup
│   └── update_mongodb_schema.py  # Schema update
└── docs/                   # Project docs & diagrams
```

| Component | Description | Details |
|-----------|-------------|---------|
| **NL2NoSQL.ipynb** | Sync notebook demo. For concept validation and interactive testing | [Notebook Guide](#notebook) |
| **module/** | Async production module. Includes Reflection system | [Module README](module/README.md) |
| **scripts/** | MongoDB/Cosmos DB setup and schema management scripts | [Scripts Guide](#scripts) |

---

## Tech Stack

| Area | Technology |
|------|-----------|
| **LLM** | Azure OpenAI — gpt-5.3-chat (main), gpt-5-mini (Reflection) |
| **Auth** | Microsoft Entra ID (DefaultAzureCredential) |
| **Database** | Azure Cosmos DB for MongoDB |
| **Async Driver** | motor (module) / pymongo (notebook) |
| **Package Manager** | uv |
| **Language** | Python 3.10+ |

---

## Quick Start

### 1. Environment Setup

```bash
# Clone repository
git clone <repo-url> && cd nl2nosql

# Create .env file (root or module/)
cp module/.env.example module/.env
# Fill in: AZURE_OPENAI_ENDPOINT, MONGODB_URI, etc.
```

### 2. Run Notebook

```bash
# Install notebook dependencies
uv sync

# Open NL2NoSQL.ipynb in Jupyter
```

### 3. Run Module

```bash
cd module
uv sync

# Run tests (7 scenarios)
python test_nl2nosql.py
```

### 4. DB Initial Setup (Optional)

```bash
# Sample data + schema + indexes
python scripts/setup_mongodb.py

# Schema update only
python scripts/update_mongodb_schema.py
```

---

## Processing Pipeline

<p align="center">
  <img src="docs/pipeline.svg" alt="Processing Pipeline" width="640"/>
</p>

| Stage | Role | Model |
|-------|------|-------|
| **Stage 1** | Schema loading · system prompt generation (TTL cache 300s) | — |
| **Stage 2** | Intent analysis · Tool Calling · MongoDB query generation | gpt-5.3-chat |
| **Stage 3** | Alias resolution · projection whitelist · query execution | — |
| **Stage 4** | Multi-Perspective quality evaluation (4 perspectives) | gpt-5-mini |
| **Stage 5** | On failure: Refine / Alternative / Fallback | gpt-5-mini |

---

<a id="notebook"></a>
## NL2NoSQL.ipynb — Notebook Demo

**Purpose**: Proof of Concept (PoC) and interactive experimentation in a single notebook

| Section | Content |
|---------|---------|
| §1 Environment Setup | `.env` loading, env var validation |
| §2 Client Init | AzureOpenAI + MongoClient (Entra ID auth) |
| §3 Schema Loading | Metadata cache from `schema_registry` |
| §4 Utilities | Alias resolution, projection whitelist, sort conversion |
| §5 Tool Definitions | `search_products`, `get_product_stats` + JSON schemas |
| §6 Main Processing | `build_system_prompt()`, `process_question()` |
| §7 Tests | General questions + product search questions |

**Characteristics**: Synchronous, `pymongo`, no Reflection. Shares the same schema/DB as the module.

---

<a id="scripts"></a>
## Scripts

| Script | Purpose | Usage |
|--------|---------|-------|
| `setup_mongodb.py` | Full DB setup (product data + schema + indexes) | `python scripts/setup_mongodb.py [--reset] [--skip-data]` |
| `update_mongodb_schema.py` | Schema update only (based on `schema.py`) | `python scripts/update_mongodb_schema.py` |

---

## Environment Variables

Set Azure OpenAI and MongoDB connection details in your `.env` file.
See [module/README.md](module/README.md#environment-variables) for the full list.

> No API Keys are used. Authentication is via `DefaultAzureCredential` (Entra ID).

---

## License

MIT
