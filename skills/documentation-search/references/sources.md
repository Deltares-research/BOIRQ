# Indexed documentation sources

| File | Content |
|---|---|
| 11212820-002-GEO-0002 Technical design of Hydra-Ring 25.2.2 | Design of the Hydra-Ring calculation core |
| 11212820-002-GEO-0003 Technical reference manual of Hydra-Ring 25.2.2 | Methods: FBC, time integration, failure probabilities |
| Systeemdocumentatie Hydra-NL | Hydra-NL system documentation (PR3506) |
| gebruikershandleiding-hydra-nl-2-9-2 (pp. 145-214) | Hydra-NL 2.9.2 user manual, appendices from "A Definities Hydra-NL" onwards |
| statistiek_en_modelonzekerheden_hij_en_vzm_in_hydra-nl_definitief_ | HKV PR3598.10 (2017): HIJ and VZM statistics, Rhine-lake correlation, model uncertainty |

## Key facts from the HKV report (verify via search before quoting)

- Model uncertainty water level: normal, no bias. HIJ sigma 0.25 m used (0.15 m with Europoortkering open); VZM sigma 0.30 m.
- Wave factors on Hm0, Tm-1,0, Tp: narrow waters (HIJ) 0.96/0.27, 1.03/0.13, 1.03/0.13; wide waters (VZM) 0.94/0.15, 0.89/0.04, 0.99/0.07 (mu/sigma).
- VZM level waves are trapezoids: B = 30 days, Ntrap = 6 in the new statistics.
- Rhine-lake correlation: model CS, sigma 1.2, window 15 days, Rhine delay 3.5 days.

## Rebuilding / extending the index

```bash
python src/rag/add_documents.py --index faiss_index_local "path/to/file.pdf:START-END"
```

Copy the updated index to `src/rag/faiss_index_local` (used by the agent; the Docker image copies the root one).
