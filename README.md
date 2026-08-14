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

### 3. Run

**Terminal (interactive loop):**

```bash
python run_agent.py
```

**Streamlit web interface:**

```bash
streamlit run src/agent/app.py
```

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

```
User question (natural language)
       │
       ▼
  BOIAgent  (src/agent/agent.py)
       │
       └─► dllmforge.SimpleAgent (LangGraph StateGraph)
                   │
                   ├─ execute_hrd_sql ──► HRD SQLite database (read-only)
                   └─ execute_boi_sql ──► BOI output SQLite database (read-only)
       │
       ▼
  Answer + reasoning steps + executed SQL
```

**Provider routing modes:**

| Provider | Tool routing | Notes |
|---|---|---|
| `deltares` | text-based JSON routing | Deltares-hosted open-source model |
| `ollama` | text-based JSON routing | Local, free, no API key required |
| `azure-openai` | native tool calling | Microsoft Azure |
| `openai` | native tool calling | OpenAI API |

**Design principles:**
- **Transparent** — every SQL query is shown in the UI and terminal
- **No extrapolation** — system prompt and executor block any write or unsafe operations
- **Traceable** — every answer references the dataset, location, and table
- **Read-only** — write operations are blocked in `executor.py`

---

## Project structure

```
BOIRQ/
├── .env                          ← Environment variables template
├── requirements.txt
├── run_agent.py                  ← Terminal interactive runner
├── data/
│   ├── boi_output.sqlite         ← BOI output database (ETL result)
│   └── testset VOW AI BER/
│       └── B2035_Benedenrijn_aslocaties_v01bs/
│           ├── as_0001_AM_km0252/   ← 388 location folders
│           └── ...
└── src/
    ├── agent/
    │   ├── agent.py              ← BOIAgent class (LangGraph wrapper)
    │   ├── app.py                ← Streamlit web interface
    │   ├── executor.py           ← SQL execution tool (read-only enforced)
    │   ├── schema.py             ← Database schema description builder
    │   ├── utils.py              ← Helpers (UID, LangSmith session init)
    │   └── domain_knowledge.md  ← Domain context injected into system prompt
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

