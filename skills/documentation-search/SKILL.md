---
name: documentation-search
description: Use this skill when a user asks what a Hydra-NL / Hydra-Ring concept, statistic, model uncertainty, input file or setting means or how it works (for example the Hollandsche IJssel, Volkerak-Zoommeer, Lobith discharge statistics, wave uncertainty factors, definitions), rather than asking for numbers from the BOI or HRD databases.
---

# Documentation Search Skill

## Overview

Answers conceptual and methodological questions from the indexed Hydra documentation (FAISS index in `src/rag/faiss_index_local`). Retrieval only, no LLM call. You write the answer from the returned chunks.

Indexed sources (see `references/sources.md`): Hydra-Ring technical design and reference manual, Hydra-NL system documentation, Hydra-NL user manual (appendices from p. 145), and the HKV report on HIJ/VZM statistics and model uncertainty.

## Instructions

1. Use this skill for "what/why/how" questions about the models and statistics. For concrete values at a location use `boi-sql-query`, after `location-lookup`.
2. Run `scripts/search_docs.py` with the question as the query. Documents are Dutch and English, so querying in the user's language or both works.
3. Answer only from the returned chunks. Cite the source file and heading shown in the header of each chunk.
4. If the chunks do not contain the answer, say so. Do not fill the gap from memory.
5. Combine with database results when useful, for example explain the uncertainty behind a returned value.

## Usage

```bash
python skills/documentation-search/scripts/search_docs.py "model uncertainty wave height Hollandsche IJssel" -k 5
```

## Rules

- Quote numbers exactly as in the source and name the document they came from.
- Do not mix up the HIJ (narrow waters) and VZM (wide waters) parameters.
- Treat the documents as 2017-2026 snapshots; mention the document version when it matters.
