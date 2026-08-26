import sqlite3

conn = sqlite3.connect("data/boi_output.sqlite")
conn.row_factory = sqlite3.Row

queries = [
### 2. "Wat is de verwachte waterstand bij locatie X bij windrichting WNW?"

"""
SELECT ip.terugkeertijd_jaar, ip.kering_status,
       ip.zeewaterstand_m_nap, ip.rijnafvoer_m3s,
       ip.windsnelheid_ms, ip.waterstand_m_nap, ip.ov_freq_pct
FROM illustratiepunten ip
JOIN locaties l ON ip.locatie_id = l.locatie_id
WHERE l.locatie_code = 'as_0001_AM_km0252'
  AND ip.windrichting = 'WNW'
  AND ip.kering_status = 'geopend'
ORDER BY ip.terugkeertijd_jaar;
""", 

### 3. "Bij welke locaties overschrijdt de waterstand 5 meter bij T=1000?"

"""
SELECT l.locatie_code, l.x_coordinaat, l.y_coordinaat, w.waterstand_m_nap
FROM waterstanden w
JOIN locaties l ON w.locatie_id = l.locatie_id
WHERE w.terugkeertijd_jaar = 1000
  AND w.waterstand_m_nap > 5.0
ORDER BY w.waterstand_m_nap DESC;
""",

### 4. "Wat zijn de dominante condities bij T=10000 voor locatie X?"

"""
SELECT h.kering_status, h.bijdrage_ov_freq_pct,
       h.windrichting, h.windrichting_bijdrage_pct,
       h.zeewaterstand_m_nap, h.rijnafvoer_m3s,
       h.windsnelheid_ms, h.waterstand_m_nap
FROM hoofdillustratiepunten h
JOIN locaties l ON h.locatie_id = l.locatie_id
WHERE l.locatie_code = 'as_0001_AM_km0252'
  AND h.terugkeertijd_jaar = 10000;
""",

### 5. "Wat is het 95e percentiel van de windsnelheid bij T=100?"

"""
SELECT l.locatie_code, p.kering_categorie, p.waarde AS windsnelheid_ms
FROM percentielen p
JOIN locaties l ON p.locatie_id = l.locatie_id
WHERE l.locatie_code = 'as_0001_AM_km0252'
  AND p.terugkeertijd_jaar = 100
  AND p.parameter = 'windsnelheid'
  AND p.percentiel = 95;
""",

### 6. Conditionele zeewaterstand bij windrichting WNW, gesloten kering, T=10
"""
SELECT pw.percentiel, pw.waarde AS zeewaterstand_m_nap
FROM percentielen_per_windrichting pw
JOIN locaties l ON pw.locatie_id = l.locatie_id
WHERE l.locatie_code = 'as_0001_AM_km0252'
  AND pw.terugkeertijd_jaar = 10
  AND pw.parameter = 'zeewaterstand'
  AND pw.kering_categorie = 'gesloten'
  AND pw.windrichting = 'WNW'
ORDER BY pw.percentiel;
""",
### 7. Frequentielijn (waterstand-frequentiecurve) voor interpolatie
"""
SELECT f.waterstand_m_nap, f.overschrijdingsfrequentie
FROM frequentielijn f
JOIN locaties l ON f.locatie_id = l.locatie_id
WHERE l.locatie_code = 'as_0001_AM_km0252'
ORDER BY f.waterstand_m_nap;
"""   
]

# Voorbeeld: waterstand opvragen
for q in queries:
    print("\n=== QUERY ===")
    print(q.strip())
    print("=== RESULT ===")
    cursor = conn.execute(q)
    rows = cursor.fetchall()
    for r in rows:
        print(dict(r))
conn.close()