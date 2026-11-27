# Query patterns

## BOI output: design water level at a location

```sql
SELECT l.locatie_code, w.terugkeertijd_jaar, w.waterstand_m_nap
FROM locaties l
JOIN waterstanden w ON w.locatie_id = l.locatie_id
WHERE l.locatie_code = 'as_0091_AM_km0261'
ORDER BY w.terugkeertijd_jaar;
```

## BOI output: locations above a threshold for a return period

```sql
SELECT l.locatie_code, w.waterstand_m_nap
FROM locaties l
JOIN waterstanden w ON w.locatie_id = l.locatie_id
WHERE w.terugkeertijd_jaar = 100 AND w.waterstand_m_nap > 3
ORDER BY w.waterstand_m_nap DESC;
```

## BOI output: decimeringshoogte for one or more locations (default 100 -> 1000 years)

Always use `waterstanden` with exact `terugkeertijd_jaar` values, never `frequentielijn`.

```sql
SELECT l.locatie_code,
       w1.waterstand_m_nap AS waterstand_100,
       w2.waterstand_m_nap AS waterstand_1000,
       ROUND(w2.waterstand_m_nap - w1.waterstand_m_nap, 3) AS decimeringshoogte_m
FROM locaties l
JOIN waterstanden w1 ON w1.locatie_id = l.locatie_id AND w1.terugkeertijd_jaar = 100
JOIN waterstanden w2 ON w2.locatie_id = l.locatie_id AND w2.terugkeertijd_jaar = 1000
WHERE l.locatie_code IN ('as_0111_NI_km0972', 'as_0131_NI_km0974')
ORDER BY l.locatie_code;
```

For another factor-10 pair, change both `terugkeertijd_jaar` values (for example 1000 and 10000).

## BOI output: difference between two return periods (decimeringshoogte)

```sql
SELECT l.locatie_code,
       w2.waterstand_m_nap - w1.waterstand_m_nap AS verschil_m
FROM locaties l
JOIN waterstanden w1 ON w1.locatie_id = l.locatie_id AND w1.terugkeertijd_jaar = 100
JOIN waterstanden w2 ON w2.locatie_id = l.locatie_id AND w2.terugkeertijd_jaar = 1000;
```

## HRD: bed level of a location

```sql
SELECT Name, BedLevel FROM HRDLocations WHERE Name = 'as_0091_AM_km0261';
```

## HRD: ZWL for a barrier state, wind direction and discharge

```sql
SELECT loc.Name, wd.Direction, inp1.Value AS discharge_rijn, res.Value AS zwl
FROM HRDLocations loc
JOIN HydroDynamicData hdd ON hdd.HRDLocationId = loc.HRDLocationId
JOIN HRDWindDirections wd ON wd.HRDWindDirectionId = hdd.HRDWindDirectionId
JOIN HydroDynamicInputData inp1
     ON inp1.HydroDynamicDataId = hdd.HydroDynamicDataId AND inp1.HRDInputColumnId = 1
JOIN HydroDynamicResultData res
     ON res.HydroDynamicDataId = hdd.HydroDynamicDataId AND res.HRDResultColumnId = 1
WHERE loc.Name = 'as_0091_AM_km0261'
  AND hdd.ClosingSituationId = 2
  AND wd.Direction = 247.5
  AND inp1.Value = 600;
```

## Locations in an area

```sql
SELECT Name, XCoordinate, YCoordinate
FROM HRDLocations
WHERE XCoordinate BETWEEN 125000 AND 131000
  AND YCoordinate BETWEEN 422000 AND 428000;
```

## Combining both databases

BOI and HRD are separate files and cannot be joined in one query. Run two queries and join on the location code (`locatie_code` = `Name`).

## Performance

`HydroDynamicData` has about 3.3 million rows and the input table about 10 million. Always filter on location first.
