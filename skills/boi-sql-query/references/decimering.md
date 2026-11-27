
# Decimeringshoogte (decimation height)

## Definition

"Absoluut verschil in hoogte tussen een waterstand met een bepaalde overschrijdingsfrequentie en een waterstand met een overschrijdingsfrequentie, die een factor 10 hoger of lager is."

In English: the absolute difference in water level between two water levels whose exceedance frequencies differ by a factor of 10 (return periods a factor 10 apart). The result is in metres.

## Steps

1. Resolve the location with the `find_location` tool if the user gives a place name.
2. Choose two return periods a factor 10 apart. Default: 100 and 1000 years. Use other periods only if the user asks, and only if they are exactly a factor 10 apart (for example 1000 and 10000).
3. Query both levels from the BOI output database, table `waterstanden`. Use the "difference between two return periods (decimeringshoogte)" pattern in `query_patterns.md`.
4. Decimeringshoogte = `waterstand_m_nap` (longer return period) - `waterstand_m_nap` (shorter return period), in metres.
5. Answer with both levels, both return periods, the location and the resulting value in m.

## Rules

- Use the table `waterstanden`, not `frequentielijn`. In this database the exceedance frequency and water level for this calculation refer to the design points, which are stored in `waterstanden` (return periods such as 1, 100, 1000).
- The table `frequentielijn` also has correct values, but they usually are not at the design points. They lie at uneven points on the frequency line (for example 5.2 or 10.1 years), so two of them are rarely a clean factor 10 apart.
- The two return periods must differ by exactly a factor 10. If a requested period is missing for a location, say so and do not interpolate or invent values.
- Never invent values. If the query returns no rows, say so.

## Example

Illustration only, not data from the database.

A water level of +4.00 m NAP occurs on average once in 1,000 years (probability 1/1,000 per year). A more extreme level of +4.80 m NAP occurs once in 10,000 years (probability 1/10,000 per year). The height difference (4.80 - 4.00) is 0.80 m. This is the decimeringshoogte.
