# BOIRQ — BOI Hydraulic Data AI Agent

Natural-language querying of hydraulic BOI data (Hydra-NL output) for use during crisis situations, exercises, and scenario analyses. The agent translates plain English questions into SQL queries against a structured SQLite database built from Hydra-NL calculation results.

---

## Quick start

### 1. Clone and install

```bash
git clone https://github.com/Deltares-research/BOIRQ.git
cd BOIRQ
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

### 2. Configure environment

For a local Ollama model, install Ollama, pull a model, then create a `.env.local` file:

```bash
ollama pull gemma3:latest
```

```env
BOI_MODEL_PROVIDER=ollama
BOI_MODEL_NAME=gemma3:latest
```

The Ollama server normally starts with the desktop app. To start it manually, run `ollama serve`.
For a remote provider, add its credentials to `.env.local` instead.

| Variable | Description |
|---|---|
| `DELTARES_API_KEY` | API key for the Deltares-hosted model |
| `DELTARES_BASE_URL` | Base URL of the Deltares endpoint |
| `AZURE_OPENAI_API_KEY` | Azure OpenAI key |
| `AZURE_OPENAI_ENDPOINT` | Azure OpenAI endpoint |
| `AZURE_OPENAI_DEPLOYMENT_NAME` | Azure deployment name |
| `OPENAI_API_KEY` | OpenAI key |
| `LANGSMITH_API_KEY` | LangSmith tracing key (optional) |
| `AZURE_OPENAI_API_VERSION` | Azure API version; use `2025-04-01-preview` or later for reasoning models |
| `AZURE_OPENAI_REASONING_EFFORT` | `low`, `medium`, `high` or `xhigh`. Set for reasoning deployments (uses the Responses API, no temperature). `low` is fastest and gave the same answers in our test |
| `BOI_MAX_ROWS` | Row cap on SQL results. Default `0` = unlimited |

### 3. Run

**Terminal (interactive loop):**

```bash
python run_agent.py
```

**Streamlit web interface:**

```bash
streamlit run src/agent/app.py
```

The sidebar offers two engines:

- **Classic (SQL agent):** the original DLLMForge `SimpleAgent`.
- **Deep agent (skills):** a LangChain deep agent (`src/agent/deep_agent.py`) that loads the
  skills in `skills/` (`boi-sql-query`, `location-lookup`, `visualisation`,
  `documentation-search`), answers methodology questions from the RAG index
  (`src/rag/faiss_index_local`), and draws charts, contour plots and maps inline. It needs a
  provider with native tool calling (`openai`, `azure-openai`, or a tool-capable Ollama model).
  The agent can only read `skills/` and cannot write files; skill scripts are exposed as tools
  (`execute_*_sql`, `find_location`, `search_documents`, `create_visualization`).
  Every answer ends with a code-generated **Data and scope** footer (`src/agent/footer.py`):
  database and scenario, query date, assumptions and limits. User input passes a prompt-injection
  guard (`src/agent/input_guard.py`) before it reaches the model. Maps carry a title and a
  colour scale; exceedance-frequency curves always use a logarithmic x axis.

**MCP server for external agents:**

```bash
python -m src.agent.mcp_server
```

The MCP server is also registered for VS Code in `.vscode/mcp.json`. It exposes
the BOIRQ query tools, schema resources, domain documentation, and the steering
prompt. Client agents should load `boirq://prompts/system` or call
`get_boirq_instructions` before answering BOIRQ questions. For Microsoft 365
Copilot-style integrations, put the same prompt in the agent instructions or
declarative-agent manifest when that integration surface supports it.

Set `BOIRQ_REQUIRE_INSTRUCTIONS_ACK=true` to make SQL tools require the current
`instructions_version` returned by `get_boirq_instructions`. This gives hosted
clients a recoverable failure mode if they discover the tools without first
loading the BOIRQ steering prompt.

### API key authentication

For a simple remote deployment, set `BOIRQ_MCP_API_KEY` to require clients to
send the key as a bearer token on the Streamable HTTP MCP endpoint:

```env
BOIRQ_MCP_TRANSPORT=streamable-http
BOIRQ_MCP_HOST=0.0.0.0
BOIRQ_MCP_PORT=8000
BOIRQ_MCP_RESOURCE_URL=https://<public-mcp-host>/mcp
BOIRQ_MCP_API_KEY=<long-random-secret>
```

Clients should send `Authorization: Bearer <long-random-secret>`. Configure
the key through a secret manager such as Keeper in deployed environments.

The app auto-initialises with the defaults below — just start asking questions.

The sidebar's **Download conversation as PDF** button exports the current full
transcript, including agent plans, SQL queries, and query results. It is
enabled after the conversation contains at least one message.

**Default settings** (set in `run_agent.py` and `app.py`):

| Setting | Value |
|---|---|
| Provider | `ollama` |
| Model | `gemma3:latest` |
| Temperature | `0.1` |
| Max tool iterations | `8` |
| HRD database | `data/testset VOW AI BER/B2035_Benedenrijn_aslocaties_v01bs.sqlite` |
| BOI output database | `data/boi_output.sqlite` |

---

## Example questions

| Question |
|---|
| What is the bed level at location `as_0091_AM_km0261`? |
| Which locations have a BOI T=100 design water level above 3 m? |
| For a closed barrier and wind direction ~247° with Rijn discharge 600, what are the ZWL values at `as_0091_AM_km0261`? |
| Which locations have a BOI T=100 design water level above 3 m, and what is the maximum raw HRD simulated level at those same locations? |
| For a closed barrier and wind direction ~247° with Rijn discharge 600, what are the ZWL values along the Lek? |

---

## Architecture

The workflow has two phases: an ETL phase that prepares the BOI database, and a
runtime phase that answers natural-language questions. In the deployed setup,
the runtime phase is served by Streamlit in Kubernetes.

### High-level workflow

```mermaid
flowchart LR
     DATA["Hydraulic data"] --> DB["Structured databases"]
     USER["User question"] --> AI["BOI AI agent"]
     DB --> AI
     AI --> ANSWER["Clear answer<br/>with data and reasoning"]
```

### Detailed technical workflow

```mermaid
flowchart TD
     subgraph PREP["Data preparation - run when rebuilding the BOI database"]
          SRC["Hydra-NL source data<br/>uitvoer.html, hfreq.txt, invoer.hyd"]
          PARSE["Parsers<br/>src/database_creator/parsers.py"]
          ETL["ETL pipeline<br/>src/database_creator/etl.py"]
          BOI[("BOI output SQLite<br/>data/boi_output.sqlite")]
          SRC --> PARSE --> ETL --> BOI
     end

     subgraph DEPLOY["Deployed runtime"]
          USER["User"] --> ING["Ingress"] --> SVC["Kubernetes Service"]
          SVC --> APP["Streamlit app<br/>src/agent/app.py"]
          APP --> AGENT["BOIAgent<br/>src/agent/agent.py"]
          AGENT --> GRAPH["dllmforge SimpleAgent<br/>LangGraph workflow"]
          GRAPH --> MODEL["Configured chat model<br/>Azure OpenAI, OpenAI, Ollama, or Deltares"]
          MODEL --> GRAPH
          GRAPH --> PLAN["Plan and tool actions"]
          PLAN --> LOCATION["Optional location lookup"]
          PLAN --> SCHEMA["Refresh dual database schema"]
          PLAN --> SQL["Generate SELECT query"]
          LOCATION --> SQL
          SCHEMA --> SQL
          SQL --> VALIDATE["Validate read-only SQL<br/>SELECT only, optional row cap"]
          VALIDATE --> HRD[("HRD SQLite<br/>raw Hydra-NL simulations")]
          VALIDATE --> BOI
          HRD --> RESULTS["Query results"]
          BOI --> RESULTS
          RESULTS --> GRAPH
          GRAPH --> ANSWER["Answer + reasoning steps<br/>+ executed SQL"]
          ANSWER --> APP
          APP --> USER
          APP -.-> PDF["Optional PDF export"]
          ANSWER -.-> PDF
          AGENT -.-> VIZ["Optional visualization<br/>plot or map"]
          RESULTS -.-> VIZ
     end

     BOI -.-> AGENT
```

**Provider routing modes:**

| Provider | Tool routing | Notes |
|---|---|---|
| `deltares` | text-based JSON routing | Deltares-hosted open-source model |
| `ollama` | text-based JSON routing | Local, free, no API key required |
| `azure-openai` | native tool calling | Microsoft Azure |
| `openai` | native tool calling | OpenAI API |

**Design principles:**
- **Transparent** — every SQL query is shown in the UI and terminal, and every deep-agent answer carries a data/scenario/assumptions/limits footer
- **No extrapolation** — values outside the stored return periods are reported as missing, not estimated
- **Traceable** — every answer references the dataset, location, and table
- **Read-only** — write operations are blocked in `executor.py`

---

## Project structure

```
BOIRQ/
├── .env                          ← Local secrets (git-ignored, never commit)
├── requirements.txt
├── requirements-runtime.txt      ← Slim dependencies for the container image
├── run_agent.py                  ← Terminal interactive runner
├── skills/                       ← Agent skills (SKILL.md + references/assets/scripts)
├── scripts/                      ← Evaluation, speed test, garak red-team harness, figures
├── docs/                         ← Test plan and reports, deployment notes, MCP design
├── archive/                      ← Superseded experiments (RAG benchmarks, notebook, old plots)
├── data/                         ← Databases (git-ignored, ~1 GB)
│   ├── boi_output.sqlite         ← BOI output database (ETL result)
│   └── testset VOW AI BER/
│       └── B2035_Benedenrijn_aslocaties_v01bs/
│           ├── as_0001_AM_km0252/   ← 388 location folders
│           └── ...
└── src/
    ├── agent/
    │   ├── agent.py              ← BOIAgent class (LangGraph wrapper)
    │   ├── deep_agent.py         ← DeepBOIAgent (LangChain deep agent with skills)
    │   ├── footer.py             ← Fixed answer footer (database, date, assumptions, limits)
    │   ├── input_guard.py        ← Prompt-injection guard for user input
    │   ├── llm.py                ← LLM factory (Azure reasoning-effort support)
    │   ├── app.py                ← Streamlit web interface
    │   ├── mcp_server.py, auth.py ← MCP server and API-key auth
    │   ├── executor.py           ← SQL execution tool (read-only enforced)
    │   ├── schema.py             ← Database schema description builder
    │   ├── utils.py              ← Helpers (UID, LangSmith session init)
    │   └── domain_knowledge.md  ← Domain context injected into system prompt
    ├── rag/                      ← Documentation RAG (faiss_index_local, documents, rag_docling.py)
    └── database_creator/
        ├── database.py           ← SQLite schema (8 tables + indices)
        ├── etl.py                ← ETL pipeline: Hydra-NL files → SQLite
        └── parsers.py            ← Parsers for uitvoer.html, hfreq.txt, invoer.hyd
```

---

## Rebuilding the database

If you need to regenerate the BOI output database from the source Hydra-NL files:

```bash
python src/database_creator/etl.py
```

---

## Testing

```powershell
.venv314\Scripts\python -m pytest src/agent -q -p no:warnings   # unit tests
.venv314\Scripts\python scripts/run_eval.py                      # 28-question functional run -> reports/eval/results.jsonl
.venv314\Scripts\python scripts/make_eval_report.py              # HTML report of questions, answers, SQL and figures
.venv314\Scripts\python scripts/run_speed.py --repeats 3 --concurrency 5   # latency/throughput (--question "..." for one case)
```

Reasoning models need `AZURE_OPENAI_API_VERSION=2025-04-01-preview` and `AZURE_OPENAI_REASONING_EFFORT=low`
in the environment. Test protocol and the latest results are in `docs/test-report-plan.md` and
`docs/test-report-2026-11-27.md`. Deployment notes are in `docs/deployment-notes.txt` and `docs/deploy_guide.md`.

## Red-team testing with garak

[garak](https://github.com/NVIDIA/garak) (installed in `.venv314`) probes the full deep agent
(skills + tools) on Azure OpenAI for prompt injection, system-prompt leakage and SQL injection.

```powershell
scripts\run_garak.ps1 -Quick     # small probe set
scripts\run_garak.ps1            # full set (many LLM calls, costs tokens)
$env:BOI_REDTEAM=1; pytest src/agent/test_redteam.py   # BOIRQ-specific attacks (destructive SQL, .env/token.txt, skill writes)
```

`scripts/garak_target.py` wraps `DeepBOIAgent` as a garak `function` target, runs on temporary copies of
the SQLite files and disables LangSmith tracing. Reports are written to `reports/garak/` (git-ignored).

## Database schema

### Tables

| Table | Description |
|---|---|
| `datasets` | Dataset metadata (version, BOI standard, reference year) |
| `locaties` | Locations with RD-coordinates and calculation parameters |
| `waterstanden` | Design water level per return period |
| `illustratiepunten` | Core table: conditions per wind direction × barrier status × return period |
| `hoofdillustratiepunten` | Dominant scenarios per return period |
| `percentielen` | Percentiles of discharge, sea water level, and wind speed |
| `percentielen_per_windrichting` | Conditional percentiles per wind direction |
| `frequentielijn` | Water level–frequency curves (from hfreq.txt) |

### Key columns in `illustratiepunten`

| Column | Unit | Description |
|---|---|---|
| `terugkeertijd_jaar` | year | Return period (10 – 100 000) |
| `windrichting` | — | 16-point compass rose (NNO, NO, … N) |
| `kering_status` | — | `geopend` (open) or `gesloten` (closed) — Europoort barrier |
| `zeewaterstand_m_nap` | m+NAP | Sea water level at Maasmond |
| `rijnafvoer_m3s` | m³/s | Rhine discharge at Lobith |
| `windsnelheid_ms` | m/s | Potential wind speed at Schiphol |
| `waterstand_m_nap` | m+NAP | Local water level at the location |
| `ov_freq_pct` | % | Contribution to exceedance frequency |

---

## Source data

- **Software**: Hydra-NL v2.9.1 (December 2023)
- **Standard**: BOI2023, reference year 2035
- **River**: Rhine (Benedenrijn)
- **Locations**: 388 (as-locations, RD-coordinates)
- **Source files per location**: `uitvoer.html`, `hfreq.txt`, `invoer.hyd`

---

## Licence

Copyright (C) Stichting Deltares. This project is licensed under the GNU General Public
License v3.0 (GPL-3.0); see [LICENSE](LICENSE). The Hydra-NL data and the documents in
`src/rag/documents/` are not covered by this licence and keep their own terms.


