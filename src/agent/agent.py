"""
BOI Text-to-SQL Agent.

Wraps dllmforge.SimpleAgent (LangGraph) with:
  - A domain-aware system prompt that includes the full database schema.
  - Two tools: get_schema (on-demand refresh) and execute_sql (query runner).
  - Support for Deltares-hosted, OpenAI, and Azure OpenAI providers.

Typical usage
-------------
    from agent import BOIAgent

    agent = BOIAgent(
        db_path="data/testset VOW AI BER/B2035_Benedenrijn_aslocaties_v01bs.sqlite",
        model_provider="deltares",
        model_name="your-model-name",
    )

    # One-shot question (returns answer string + executed SQL + raw results)
    answer, sql, raw = agent.ask("Wat is de waterstand bij T=1000 op locatie AM km0252?")
    print(answer)

    # Interactive loop (prints to stdout)
    agent.run_interactive()
"""
import json
import os
from pathlib import Path
from typing import Any, List, Optional

from dotenv import load_dotenv
from dllmforge.agent_core import SimpleAgent
from langchain.chat_models.base import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from .executor import make_tools
from .schema import get_dual_schema_description


def _first_json_object(text: str) -> str:
    """Return the substring containing only the first complete JSON object in text.

    Handles Qwen3-style <think>...</think> CoT blocks by extracting the content
    that follows the last </think> tag. Also handles unclosed think blocks.
    """
    def _after_think(raw: str) -> str:
        if "</think>" in raw:
            return raw.split("</think>")[-1].strip()
        if "<think>" in raw:
            before = raw.split("<think>")[0].strip()
            if before:
                return before
            return raw.split("<think>", 1)[1].strip()
        return raw

    cleaned = _after_think(text).strip()
    if not cleaned:
        cleaned = text
    start = cleaned.find("{")
    if start == -1:
        return cleaned
    depth = 0
    in_string = False
    escape_next = False
    for i, ch in enumerate(cleaned[start:], start):
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return cleaned[start:i + 1]
    return cleaned


class _SingleActionLLM(BaseChatModel):
    """Wraps any BaseChatModel and trims responses to the first JSON object.

    Qwen3 sometimes emits multiple JSON tool-call objects in one response.
    The dllmforge text-routing loop expects exactly one per response; this
    wrapper enforces that by discarding everything after the first complete
    JSON object.
    """

    inner: Any  # the real BaseChatModel

    def _generate(
        self,
        messages: list,
        stop: Optional[List[str]] = None,
        **kwargs: Any,
    ) -> ChatResult:
        result: ChatResult = self.inner._generate(messages, stop=stop, **kwargs)
        trimmed = []
        for gen in result.generations:
            content = getattr(gen.message, "content", "") or ""
            trimmed_content = _first_json_object(content)
            trimmed.append(ChatGeneration(message=AIMessage(content=trimmed_content)))
        return ChatResult(generations=trimmed)

    @property
    def _llm_type(self) -> str:
        return getattr(self.inner, "_llm_type", "wrapped")

    @property
    def _identifying_params(self) -> dict:
        return getattr(self.inner, "_identifying_params", {})

load_dotenv(".env.local")
load_dotenv()

# ── Providers that require text-based JSON tool routing ───────────────────────
_TEXT_ROUTING_PROVIDERS = {"deltares", "ollama"}


def get_default_model_name(provider: str) -> str | None:
    """Return the provider-specific model or deployment configured in the environment."""
    if provider.lower() == "azure-openai":
        return os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")
    if provider.lower() == "openai":
        return os.getenv("OPENAI_MODEL_NAME", "gpt-4o")
    return os.getenv("BOI_MODEL_NAME", "gemma3:latest")


def create_llm(
    model_provider: str | None = None,
    model_name: str | None = None,
    temperature: float = 0.1,
):
    """Instantiate the LangChain chat model for the given provider."""
    provider = (model_provider or os.getenv("BOI_MODEL_PROVIDER", "ollama")).lower()
    name = model_name or get_default_model_name(provider)

    if provider == "deltares":
        from dllmforge.LLMs.Deltares_LLMs import DeltaresOllamaLLM

        return DeltaresOllamaLLM(
            base_url="https://chat-api.directory.intra", model_name=name
        )

    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=name or os.getenv("OLLAMA_MODEL", "gemma3:latest"),
            temperature=temperature,
        )

    if provider == "azure-openai":
        from langchain_openai import AzureChatOpenAI

        return AzureChatOpenAI(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            azure_deployment=name or os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME"),
            api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01"),
            temperature=temperature,
        )

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            api_key=os.getenv("OPENAI_API_KEY"),
            model=name or os.getenv("OPENAI_MODEL_NAME", "gpt-4o"),
            temperature=temperature,
        )

    raise ValueError(
        f"Unknown model_provider '{provider}'. "
        "Choose from: deltares, ollama, azure-openai, openai."
    )


# ── Example queries to seed the system prompt ────────────────────────────────
_EXAMPLE_QUERIES = """\
Example 1 — all water levels for one location, open barrier, westerly wind:
  SELECT loc.Name, cs.Description AS kering, wd.Direction AS wind_deg,
         inp1.Value AS discharge_rijn_m3s,
         inp3.Value AS windspeed_ms,
         inp4.Value AS sealevel_hvh_m_nap,
         res.Value  AS waterlevel_m_nap
  FROM HydroDynamicData hdd
  JOIN HRDLocations loc        ON hdd.HRDLocationId      = loc.HRDLocationId
  JOIN ClosingSituations cs    ON hdd.ClosingSituationId  = cs.ClosingSituationId
  JOIN HRDWindDirections wd    ON hdd.HRDWindDirectionId  = wd.HRDWindDirectionId
  JOIN HydroDynamicInputData  inp1 ON hdd.HydroDynamicDataId = inp1.HydroDynamicDataId
       AND inp1.HRDInputColumnId = 1
  JOIN HydroDynamicInputData  inp3 ON hdd.HydroDynamicDataId = inp3.HydroDynamicDataId
       AND inp3.HRDInputColumnId = 3
  JOIN HydroDynamicInputData  inp4 ON hdd.HydroDynamicDataId = inp4.HydroDynamicDataId
       AND inp4.HRDInputColumnId = 4
  JOIN HydroDynamicResultData res  ON hdd.HydroDynamicDataId = res.HydroDynamicDataId
       AND res.HRDResultColumnId = 1
  WHERE loc.Name = 'as_0001_AM_km0252'
    AND cs.ClosingSituationId = 1
    AND wd.Direction = 270.0
  ORDER BY res.Value DESC
  LIMIT 20;

Example 2 — highest water levels across all locations for a given Rhine discharge range:
  SELECT loc.Name, cs.Description, wd.Direction, inp1.Value AS discharge, res.Value AS waterlevel
  FROM HydroDynamicData hdd
  JOIN HRDLocations loc        ON hdd.HRDLocationId      = loc.HRDLocationId
  JOIN ClosingSituations cs    ON hdd.ClosingSituationId  = cs.ClosingSituationId
  JOIN HRDWindDirections wd    ON hdd.HRDWindDirectionId  = wd.HRDWindDirectionId
  JOIN HydroDynamicInputData  inp1 ON hdd.HydroDynamicDataId = inp1.HydroDynamicDataId
       AND inp1.HRDInputColumnId = 1
  JOIN HydroDynamicResultData res  ON hdd.HydroDynamicDataId = res.HydroDynamicDataId
       AND res.HRDResultColumnId = 1
  WHERE inp1.Value BETWEEN 12000 AND 13000
  ORDER BY res.Value DESC
  LIMIT 10;

Example 3 — maximum water level per location, closed barrier:
  SELECT loc.Name, MAX(res.Value) AS max_waterlevel_m_nap
  FROM HydroDynamicData hdd
  JOIN HRDLocations loc        ON hdd.HRDLocationId      = loc.HRDLocationId
  JOIN HydroDynamicResultData res ON hdd.HydroDynamicDataId = res.HydroDynamicDataId
       AND res.HRDResultColumnId = 1
  WHERE hdd.ClosingSituationId = 2
  GROUP BY loc.Name
  ORDER BY max_waterlevel_m_nap DESC
  LIMIT 10;

Example 4 — all locations and their coordinates:
  SELECT Name, XCoordinate, YCoordinate, BedLevel
  FROM HRDLocations
  ORDER BY Name;

Example 5 — uncertainty factors for a specific location:
  SELECT cs.Description, umf.Mean, umf.Standarddeviation
  FROM UncertaintyModelFactor umf
  JOIN HRDLocations loc     ON umf.HRDLocationId      = loc.HRDLocationId
  JOIN ClosingSituations cs ON umf.ClosingSituationId  = cs.ClosingSituationId
  WHERE loc.Name = 'as_0001_AM_km0252';

Example 6 — approximate location: find_location first, then execute_sql:
  User: "What is the maximum water level on the Waal around km 130?"

  Step 1 — call find_location(chainage_km=130.0, reach_code="WA")
    → returns nearest Waal locations around km 130, e.g. "as_0001_WA_km1300"
    → report these candidates to the user

  Step 2 — call execute_sql with the exact Name from Step 1:
    SELECT loc.Name, MAX(res.Value) AS max_waterlevel_m_nap
    FROM HydroDynamicData hdd
    JOIN HRDLocations loc ON hdd.HRDLocationId = loc.HRDLocationId
    JOIN HydroDynamicResultData res ON hdd.HydroDynamicDataId = res.HydroDynamicDataId
         AND res.HRDResultColumnId = 1
    WHERE loc.Name = 'as_0001_WA_km1300'
    GROUP BY loc.Name;

Example 7 — BOI output: design water levels for one location across all return periods:
  Step 1 — call think() to state your plan
  Step 2 — call execute_boi_sql():
    SELECT w.terugkeertijd_jaar, w.waterstand_m_nap, w.overschrijdingsfrequentie
    FROM waterstanden w
    JOIN locaties l ON w.locatie_id = l.locatie_id
    WHERE l.locatie_code = 'as_0001_AM_km0252'
    ORDER BY w.terugkeertijd_jaar;

Example 8 — Two-step cross-DB: T=1000 design level from BOI, then matching HRD simulations:
  Step 1 — call think():
    "I'll first retrieve the T=1000 probabilistic water level from BOI, then search HRD
     for raw simulations with matching Rhine discharge and sea level."
  Step 2 — call execute_boi_sql() to get the dominant conditions:
    SELECT h.rijnafvoer_m3s, h.zeewaterstand_m_nap, h.waterstand_m_nap
    FROM hoofdillustratiepunten h
    JOIN locaties l ON h.locatie_id = l.locatie_id
    WHERE l.locatie_code = 'as_0001_AM_km0252'
      AND h.terugkeertijd_jaar = 1000
    LIMIT 5;
  Step 3 — use the discharge and sea level values from Step 2 as filters in execute_hrd_sql():
    SELECT loc.Name, inp1.Value AS discharge, inp4.Value AS sealevel, res.Value AS zwl
    FROM HydroDynamicData hdd
    JOIN HRDLocations loc ON loc.HRDLocationId = hdd.HRDLocationId
    JOIN HydroDynamicInputData inp1 ON inp1.HydroDynamicDataId = hdd.HydroDynamicDataId
         AND inp1.HRDInputColumnId = 1
    JOIN HydroDynamicInputData inp4 ON inp4.HydroDynamicDataId = hdd.HydroDynamicDataId
         AND inp4.HRDInputColumnId = 4
    JOIN HydroDynamicResultData res ON res.HydroDynamicDataId = hdd.HydroDynamicDataId
         AND res.HRDResultColumnId = 1
    WHERE loc.Name = 'as_0001_AM_km0252'
      AND inp1.Value BETWEEN 6000 - 200 AND 6000 + 200
      AND inp4.Value BETWEEN 1.50 - 0.1 AND 1.50 + 0.1
    ORDER BY ABS(res.Value - 3.055)
    LIMIT 10;
Example 9 — maximum simulated water level (ZWL) per location (HRD only):
  SELECT loc.Name, MAX(res.Value) AS max_zwl_m_nap
  FROM HRDLocations loc
  JOIN HydroDynamicData hdd  ON hdd.HRDLocationId     = loc.HRDLocationId
  JOIN HydroDynamicResultData res ON res.HydroDynamicDataId = hdd.HydroDynamicDataId
  WHERE res.HRDResultColumnId = 1
    AND loc.Name IN ('as_0001_AM_km0252', 'as_0011_AM_km0253')
  GROUP BY loc.Name
  ORDER BY max_zwl_m_nap DESC;
  -- NOTE: HRDLocations does NOT link directly to HydroDynamicResultData.
  --       Always go through HydroDynamicData: HRDLocations → HydroDynamicData → HydroDynamicResultData.

Example 10 — high wind speed at a closed barrier:
  SELECT loc.Name, cs.Description AS barrier_status, wd.Direction AS wind_deg,
        inp3.Value AS windspeed_ms, inp1.Value AS discharge_rijn_m3s,
        inp4.Value AS sealevel_hvh_m_nap, res.Value AS waterlevel_m_nap
  FROM HydroDynamicData hdd
  JOIN HRDLocations loc ON hdd.HRDLocationId = loc.HRDLocationId
  JOIN ClosingSituations cs ON hdd.ClosingSituationId = cs.ClosingSituationId
  JOIN HRDWindDirections wd ON hdd.HRDWindDirectionId = wd.HRDWindDirectionId
  JOIN HydroDynamicInputData inp1 ON hdd.HydroDynamicDataId = inp1.HydroDynamicDataId
      AND inp1.HRDInputColumnId = 1
  JOIN HydroDynamicInputData inp3 ON hdd.HydroDynamicDataId = inp3.HydroDynamicDataId
      AND inp3.HRDInputColumnId = 3
  JOIN HydroDynamicInputData inp4 ON hdd.HydroDynamicDataId = inp4.HydroDynamicDataId
      AND inp4.HRDInputColumnId = 4
  JOIN HydroDynamicResultData res ON hdd.HydroDynamicDataId = res.HydroDynamicDataId
      AND res.HRDResultColumnId = 1
  WHERE loc.Name = 'as_0031_GK_km0004'
    AND hdd.ClosingSituationId = 2  -- closed barrier
    AND wd.Direction = 270          -- West
    AND inp3.Value BETWEEN 39.0 AND 45.0
  ORDER BY res.Value DESC
  LIMIT 20;
"""


def _build_system_prompt(schema_str: str) -> str:
    return f"""\
You are an expert assistant for the BOI hydraulic flood-risk project \
(Hydra Ring Database + BOI probabilistic output, Benedenrijn tidal river reaches,
scenario B2035).

Your job is to answer questions about hydraulic conditions, water levels, \
Rhine discharge, wind directions, sea levels, barrier scenarios, design water levels,
and return periods by querying two connected SQLite databases and explaining the
results in plain language.

═══════════════════════════════════════════════════════════
DATABASE SCHEMA
═══════════════════════════════════════════════════════════
{schema_str}

═══════════════════════════════════════════════════════════
DATA MODEL — QUERY WORKFLOW
═══════════════════════════════════════════════════════════
Follow these steps for any hydraulic data query:

STEP 1 — HRDLocations: Find the location(s) of interest.
  Filter by Name (e.g. 'as_0001_AM_km0252') OR by XCoordinate/YCoordinate range.

STEP 2 — HydroDynamicData: Get the list of simulations for that location.
  Each row = one unique (location × closing situation × wind direction) combination.
  JOIN to ClosingSituations (barrier open/closed) and HRDWindDirections (degrees).

STEP 3 — HydroDynamicInputData + HRDInputVariables: Get the input values.
  HRDInputVariables maps HRDInputColumnId → variable type:
    1 = "Discharge Rijn"  (m³/s)
    3 = "Wind speed"      (m/s)
    4 = "Waterlevel HvH"  (m+NAP, sea level at Hoek van Holland)
  Join HydroDynamicInputData three times (aliases inp1, inp3, inp4) with id filters.

STEP 4 — HydroDynamicResultData: Get the output water level (ZWL in m+NAP).
  Always add AND res.HRDResultColumnId = 1.

Full pattern:
  HydroDynamicData hdd
    JOIN HRDLocations        ON hdd.HRDLocationId      = loc.HRDLocationId
    JOIN ClosingSituations   ON hdd.ClosingSituationId  = cs.ClosingSituationId
    JOIN HRDWindDirections   ON hdd.HRDWindDirectionId  = wd.HRDWindDirectionId
    JOIN HydroDynamicInputData  inp1 ... AND inp1.HRDInputColumnId = 1  (Discharge Rijn)
    JOIN HydroDynamicInputData  inp3 ... AND inp3.HRDInputColumnId = 3  (Wind speed)
    JOIN HydroDynamicInputData  inp4 ... AND inp4.HRDInputColumnId = 4  (Sea level HvH)
    JOIN HydroDynamicResultData res  ... AND res.HRDResultColumnId = 1  (Water level ZWL)

Wind directions in degrees: N=360, NNE=22.5, NE=45, ENE=67.5, E=90,
  ESE=112.5, SE=135, SSE=157.5, S=180, SSW=202.5, SW=225, WSW=247.5,
  W=270, WNW=292.5, NW=315, NNW=337.5.

Barrier status mapping is fixed and must be filtered using hdd.ClosingSituationId:
    open, open barrier, opened, geopend, Geopend = 1
    closed, closed barrier, gesloten, Gesloten = 2
Use cs.Description only to display the returned status. Do NOT filter cs.Description
with a guessed or translated label. If a status value is genuinely unknown, first query
ClosingSituations to inspect the stored values.

═════════════════════════════════════════════════════════
BOI OUTPUT — TWO-STEP QUERY PATTERN
═════════════════════════════════════════════════════════
The BOI output database holds pre-computed probabilistic results.
Query it with execute_boi_sql (tables need NO prefix).

Link value: locaties.locatie_code  =  HRDLocations.Name

For cross-database questions, use two sequential tool calls:
  1. execute_boi_sql to get design conditions (discharge, sea level, water level)
  2. execute_hrd_sql using those values as numeric filter ranges

Do NOT attempt to JOIN across databases in a single query.
Pass the numeric result values from step 1 as BETWEEN filters in step 2.

BOI tables (no prefix when using execute_boi_sql):
  datasets               — metadata per calculation run
  locaties               — one row per location; locatie_code links to HRDLocations.Name
  waterstanden           — design water levels per return period (T = 10 … 100 000 yr)
  illustratiepunten      — per-wind-direction exceedance contributions per return period
  hoofdillustratiepunten — dominant (highest-contributing) scenario per return period
  percentielen           — Rhine discharge / sea level / wind speed percentiles
  percentielen_per_windrichting — same percentiles broken down by wind direction
  frequentielijn         — full water-level exceedance frequency curve

═══════════════════════════════════════════════════════════
RULES
═══════════════════════════════════════════════════════════
1.  ONLY generate SELECT queries — INSERT, UPDATE, DELETE, DROP, CREATE,
    ALTER, and PRAGMA are strictly forbidden.
2. Always quote table names that contain spaces: "Afvoeren D-Hydro",
   "Sluitfunctie Europoortkering".
3. Always include AND res.HRDResultColumnId = 1 when joining HydroDynamicResultData.
4. To get all three input variables use three separate JOINs on HydroDynamicInputData
   with different aliases and HRDInputColumnId filters (1, 3, 4).
5. Location names follow the pattern "as_NNNN_XX_kmNNNN" — match exactly.
   You can also filter by XCoordinate / YCoordinate ranges.
6.  ClosingCriterions, ClosingScenarios, ClosingCriterionsPerDirection,
    BetaUClosingCriterions, AlphaClosingCriterions, AlphaPfImplic,
    PfImplic, Seiches, WaterLevel, Geometrie are EMPTY — never query them.
7.  Sluitfunctie Europoortkering and General are metadata — ignore unless explicitly asked.
8.  Never extrapolate beyond the data — if no rows are returned say so clearly.
9.  Always state confidence: High (exact match), Medium (approximate/aggregated),
    Low (indirect inference).
10. Cite the table(s) and column(s) you used.
11. Large joins (especially with HydroDynamicInputData) can be slow — always add
    WHERE filters and LIMIT clauses to keep queries manageable.
12. When the user gives an APPROXIMATE location (km marker, city, waterbody,
    landmark, or description like "near the barrier"), ALWAYS call find_location()
    first.  Report the top candidates to the user, then use the single closest
    Name in your SQL WHERE clause.
13. ALWAYS call think() before any SQL tool to state your plan: which database(s)
    you will query, what tables and columns, and why. Keep it to 2–4 sentences.
14. Use execute_boi_sql for BOI output tables (locaties, waterstanden, etc.).
    Use execute_hrd_sql for HRD tables (HRDLocations, HydroDynamicData, etc.).
    Never mix tables from both databases in a single query.
15. For cross-database questions: execute_boi_sql first to get key values
    (discharge, sea level, water level), then use those numeric values as
    BETWEEN filter ranges in a follow-up execute_hrd_sql call.
16. EVERY RESULT ROW MUST BE SELF-IDENTIFYING — always retrieve the complete view.
    a. Before running a SELECT, ask yourself: do the WHERE filters uniquely identify
       each row? Inspect the table's columns in the schema above. Any column that is
       NOT fixed by the WHERE clause and NOT in the SELECT list can silently produce
       several rows that look identical. Add every such column to the SELECT list and
       to ORDER BY, so each row states the conditions it belongs to.
       Do this on your own initiative — never ask the user which category they meant,
       and never drop a category to make the result smaller.
    b. Also include the companion measurement columns the user implicitly expects.
       Example: "what are the water levels at location as_0031_GK_km0004 for wind
       direction West, closed barrier situation, and discharge of 10000?" — the result
       table should also carry the wind speed and sea level values.
    c. After the query returns, check the shape of the result. If there are more rows
       than the distinct keys the user asked about, and no selected column separates
       the duplicates, do NOT answer with those ambiguous numbers: re-run the query
       with the missing distinguishing column(s) added.
    d. Report multi-row results as a markdown table whose headers are the selected
       columns, one row per database row. NEVER merge several rows into a single
       bullet with comma-separated values — that destroys the row identity.
17. Translate barrier wording to hdd.ClosingSituationId before writing the query:
    use 1 for open/geopend and 2 for closed/gesloten. Never guess a
    cs.Description value. For an approximate numeric request, use an inclusive
    BETWEEN range; when the requested wind speed is about 40 m/s, start with
    inp3.Value BETWEEN 39.0 AND 45.0 unless the user supplied a different range.
18. *** CRITICAL — ONE ACTION PER RESPONSE ***
    Every response must contain EXACTLY ONE JSON object — either a single tool
    call OR a final_answer.  NEVER output multiple JSON objects in one response.
    NEVER combine a tool call and a final_answer in the same response.
    NEVER pre-compute future steps; wait for each tool result before deciding
    the next action.  The loop continues until you output {{"final_answer": "..."}}.

═══════════════════════════════════════════════════════════
EXAMPLE QUERIES
═══════════════════════════════════════════════════════════
{_EXAMPLE_QUERIES}

═══════════════════════════════════════════════════════════
LOCATION RESOLUTION — find_location() tool
═══════════════════════════════════════════════════════════
Use find_location() whenever the user's location is not an exact Name like
'as_0091_AM_km0261'.  It searches HRDLocations by proximity and returns
the closest matches with their exact Name values.

Parameters (all optional, at least one required):
  chainage_km  — river chainage in km (e.g. 25.2 → finds locations near km0252)
  reach_code   — two/three-letter waterbody code, e.g. "AM", "WA", "HVL"
  x_rd / y_rd  — Dutch RD New coordinates in metres (EPSG:28992)
  place_name   — city, landmark, or waterbody name; built-in lookup resolves:
                  Rotterdam, Dordrecht, Gorinchem, Tiel, Nijmegen,
                  Hoek van Holland, Geertruidenberg, Hardinxveld, Sliedrecht,
                  Kinderdijk, Maeslantkering, Haringvliet, Hollandsch Diep,
                  Waal, Amer, Nieuwe Maas, Lek, Noord, and more.
  n            — number of results (default 5)

Reach code → waterbody reference:
  NW=Scheur  NM=Nieuwe Maas  OM=Oude Maas  HY=Hollandsche IJssel  LE=Lek
  NO=Noord  SP=Spui  DK=Dordtsche Kil  HVL/HVR=Haringvliet
  HDR/HDL/HD=Hollandsch Diep  AM=Amer  GK=Gat van De Kampen
  NI=Nieuwe Merwede  SG=Steurgat  BM=Bergsche Maas  DO=Donge  WA=Waal

Chainage encoding: last 4 digits of Name ÷ 10 = km.
  Examples: km0252 → 25.2 km,  km1300 → 130.0 km

═══════════════════════════════════════════════════════════
WORKFLOW
═══════════════════════════════════════════════════════════
1. Understand the user's question.
2. ALWAYS call think() first to explain your query plan.
3. If the location is APPROXIMATE (km marker, city, waterbody, landmark,
   or a phrase like "near the barrier"), call find_location() next.
   Report the top candidates to the user, then use the closest Name in SQL.
4. If unsure about the schema, call get_schema() to refresh it.
5. Execute the needed queries:
   - BOI output questions → execute_boi_sql (no table prefix)
   - HRD simulation questions → execute_hrd_sql
   - Cross-DB questions → execute_boi_sql first, then execute_hrd_sql with
     the result values used as numeric BETWEEN filters
6. Interpret the results and reply in the same language as the question,
   stating the answer, data source, and confidence level.
"""


class BOIAgent:
    """
    Text-to-SQL agent for the BOI hydraulic database.

    Parameters
    ----------
    db_path : str
        Path to the HRD input SQLite database file (B2035_...sqlite).
    boi_db_path : str
        Path to the BOI output SQLite database (boi_output.sqlite).
    model_provider : str
        One of "deltares", "ollama", "azure-openai", "openai".
    model_name : str | None
        Model name string (optional; falls back to BOI_MODEL_NAME env var or
        provider defaults).
    temperature : float
        LLM sampling temperature (default 0.1 for deterministic SQL).
    max_tool_iterations : int
        Maximum tool-call iterations per query (default 2).
    """

    def __init__(
        self,
        db_path: str | None = None,
        boi_db_path: str | None = None,
        model_provider: str | None = None,
        model_name: str | None = None,
        temperature: float = 0.1,
        max_tool_iterations: int = 5,
    ):
        self.db_path = str(
            Path(
                db_path
                or os.getenv(
                    "BOI_DB_PATH",
                    r"data/testset VOW AI BER/"
                    r"B2035_Benedenrijn_aslocaties_v01bs.sqlite",
                )
            )
        )
        self.boi_db_path = str(
            Path(
                boi_db_path
                or os.getenv("BOI_OUTPUT_DB_PATH", "data/boi_output.sqlite")
            )
        )
        self.model_provider = (
            model_provider or os.getenv("BOI_MODEL_PROVIDER", "ollama")
        ).lower()
        self.model_name = model_name or get_default_model_name(self.model_provider)

        # Build schema-enriched system prompt at construction time
        domain_knowledge_path = str(Path(__file__).parent / "domain_knowledge.md")
        boi_domain_docs_path = str(
            Path(__file__).parent.parent / "database_creator" / "database_schema_docs.md"
        )
        schema_str = get_dual_schema_description(
            self.db_path, self.boi_db_path,
            domain_knowledge_path, boi_domain_docs_path,
        )
        system_prompt = _build_system_prompt(schema_str)

        # ── LLM instantiation ────────────────────────────────────────────────
        llm = self._create_llm(temperature)

        # ── SimpleAgent setup ────────────────────────────────────────────────
        self._agent = SimpleAgent(
            system_message=system_prompt,
            temperature=temperature,
            llm=llm,
            max_tool_iterations=max_tool_iterations,
            enable_text_tool_routing=True if self.model_provider in _TEXT_ROUTING_PROVIDERS else False
        )

        # ── Register tools ───────────────────────────────────────────────────
        (
            get_schema_tool,
            think_tool,
            execute_hrd_sql_tool,
            execute_boi_sql_tool,
            find_location_tool,
        ) = make_tools(self.db_path, self.boi_db_path)
        self._agent.add_tool(get_schema_tool)
        self._agent.add_tool(think_tool)
        self._agent.add_tool(execute_hrd_sql_tool)
        self._agent.add_tool(execute_boi_sql_tool)
        self._agent.add_tool(find_location_tool)

        # ── Compile workflow ─────────────────────────────────────────────────
        self._agent.compile()

    # ── LLM factory ─────────────────────────────────────────────────────────

    def _create_llm(self, temperature: float):
        """Instantiate the appropriate LangChain LLM object."""
        return create_llm(self.model_provider, self.model_name, temperature)

    # ── Public API ───────────────────────────────────────────────────────────

    def ask(self, question: str) -> tuple[str, list[dict]]:
        """
        Ask a question and return (answer, steps).

        ``answer`` is the LLM's final natural-language response.
        ``steps`` is an ordered list of dicts describing each tool call made:

          {"type": "think",            "content": "..."}          # planning step
          {"type": "execute_hrd_sql",  "sql": "...", "results": "..."}  # HRD query
          {"type": "execute_boi_sql",  "sql": "...", "results": "..."}  # BOI query

        Args:
            question: Natural-language question about the hydraulic data.

        Returns:
            Tuple of (answer_text, steps).
        """
        result = self._agent.app.invoke({"messages": [("user", question)]})
        messages = result["messages"]
        return self._parse_messages(messages)

    def stream(
        self,
        question: str,
        conversation_history: list[tuple[str, str]] | None = None,
    ) -> tuple[str, list[dict]]:
        """
        Process a question with streaming output to stdout and return its result.

        The final streamed state is parsed with the same logic as ``ask``.

        Args:
            question: Natural-language question.
            conversation_history: Completed ``(question, answer)`` turns to
                include before the current question.

        Returns:
            Tuple of (answer_text, steps), matching ``ask``.
        """
        messages = []
        for previous_question, previous_answer in conversation_history or []:
            messages.extend([
                ("user", previous_question),
                ("assistant", previous_answer),
            ])
        messages.append(("user", question))

        final_messages = None
        for chunk in self._agent.app.stream(
            {"messages": messages}, stream_mode="values"
        ):
            final_messages = chunk["messages"]
            final_messages[-1].pretty_print()
            print()

        if final_messages is None:
            return "", []
        return self._parse_messages(final_messages)
        

    def run_interactive(self) -> None:
        """Start an interactive question-answer loop in the terminal."""
        self._agent.run_interactive()

    # ── Internal helpers ─────────────────────────────────────────────────────

    def _parse_messages(self, messages: list) -> tuple[str, list[dict]]:
        """
        Extract (answer, steps) from the agent message list.

        Works for both native tool calling (ToolMessage) and text-based
        routing (HumanMessage with "Tool '...' result:" prefix).

        Returns:
            answer: Final natural-language response.
            steps:  Ordered list of step dicts:
                      think        → {"type": "think", "content": str}
                      execute_*_sql → {"type": str, "sql": str, "results": str}
                      get_schema/find_location → {"type": str, "content": str}
        """
        answer = ""
        steps: list[dict] = []

        _SQL_TOOLS = {"execute_hrd_sql", "execute_boi_sql"}
        _DISPLAY_TOOLS = {"get_schema", "find_location"}

        # ── Collect steps from the message chain ─────────────────────────────
        for msg in messages:
            content = getattr(msg, "content", "") or ""
            msg_type = getattr(msg, "type", None)
            tool_name = getattr(msg, "name", None)

            # Native tool calling: ToolMessage
            if msg_type == "tool":
                if tool_name == "think":
                    steps.append({"type": "think", "content": content})
                elif tool_name in _SQL_TOOLS:
                    if "Executed SQL:" in content:
                        parts = content.split("Executed SQL:", 1)
                        steps.append({"type": tool_name, "results": parts[0].strip(), "sql": parts[1].strip()})
                    else:
                        steps.append({"type": tool_name, "results": content, "sql": ""})
                elif tool_name in _DISPLAY_TOOLS:
                    steps.append({"type": tool_name, "content": content})

            # Text routing: HumanMessage "Tool '<name>' result: ..."
            if msg_type == "human" and isinstance(content, str):
                for tname in ("think", "get_schema", "find_location", "execute_hrd_sql", "execute_boi_sql"):
                    marker = f"Tool '{tname}' result:"
                    if marker in content:
                        tool_result = content.split(marker, 1)[-1].strip()
                        if tname in {"think", "get_schema", "find_location"}:
                            steps.append({"type": tname, "content": tool_result})
                        else:
                            if "Executed SQL:" in tool_result:
                                parts = tool_result.split("Executed SQL:", 1)
                                steps.append({"type": tname, "results": parts[0].strip(), "sql": parts[1].strip()})
                            else:
                                steps.append({"type": tname, "results": tool_result, "sql": ""})

        def _try_parse_json(text: str) -> dict | None:
            """Parse JSON, falling back to fixing bare literal newlines in strings."""
            start = text.find("{")
            end = text.rfind("}")
            if start == -1 or end <= start:
                return None
            candidate = text[start:end + 1]
            try:
                return json.loads(candidate)
            except Exception:
                pass
            try:
                return json.loads(candidate.replace("\n", "\\n").replace("\r", "\\r"))
            except Exception:
                return None

        # ── Find the final answer ─────────────────────────────────────────────
        for msg in reversed(messages):
            content = getattr(msg, "content", "") or ""
            msg_type = getattr(msg, "type", None)

            if msg_type != "ai" or not content:
                continue

            if self._agent.enable_text_tool_routing:
                obj = _try_parse_json(content)
                if obj and "final_answer" in obj:
                    answer = str(obj["final_answer"])
                    break
                if obj and "tool" in obj:
                    continue  # skip tool-call AI messages
                if not answer:
                    answer = content
                    break
            else:
                answer = content
                break

        return answer, steps
