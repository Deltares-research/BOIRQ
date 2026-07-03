"""Quick test of parsers on a single location."""
from database_creator.parsers import parse_uitvoer_html, parse_hfreq, parse_invoer_hyd

base = r"d:\LLMs\BOIRQ\data\testset VOW AI BER\B2035_Benedenrijn_aslocaties_v01bs\as_0001_AM_km0252\Berekeningen\ws"

# Parse uitvoer.html
result = parse_uitvoer_html(base + r"\uitvoer.html")

print("=== METADATA ===")
for k, v in result["metadata"].items():
    print(f"  {k}: {v}")

ws = result["waterstanden"]
print(f"\n=== WATERSTANDEN ({len(ws)} rows) ===")
for w in ws:
    print(f"  T={w['terugkeertijd_jaar']:>6}yr -> {w['waterstand_m_nap']} m+NAP")

ips = result["illustratiepunten"]
print(f"\n=== ILLUSTRATIEPUNTEN ({len(ips)} rows) ===")
for ip in ips[:3]:
    print(f"  T={ip['terugkeertijd_jaar']}, {ip['kering_status']}, {ip['windrichting']}: ws={ip.get('waterstand_m_nap')}, u={ip.get('windsnelheid_ms')}, onz_h={ip.get('onz_waterstand_m')}")
print("  ...")
for ip in ips[-3:]:
    print(f"  T={ip['terugkeertijd_jaar']}, {ip['kering_status']}, {ip['windrichting']}: ws={ip.get('waterstand_m_nap')}, u={ip.get('windsnelheid_ms')}, onz_h={ip.get('onz_waterstand_m')}")

hips = result["hoofdillustratiepunten"]
print(f"\n=== HOOFDILLUSTRATIEPUNTEN ({len(hips)} rows) ===")
for h in hips[:4]:
    print(f"  T={h['terugkeertijd_jaar']}, {h['kering_status']}: wr={h.get('windrichting')}, bijdr={h.get('bijdrage_ov_freq_pct')}%, zws={h.get('zeewaterstand_m_nap')}")

pcts = result["percentielen"]
print(f"\n=== PERCENTIELEN ({len(pcts)} rows) ===")
for p in pcts[:6]:
    print(f"  T={p['terugkeertijd_jaar']}, {p['parameter']}, p{p['percentiel']}, {p['kering_categorie']}: {p.get('waarde')}")

pwr = result["percentielen_per_windrichting"]
print(f"\n=== PERCENTIELEN PER WINDRICHTING ({len(pwr)} rows) ===")
for p in pwr[:6]:
    print(f"  T={p['terugkeertijd_jaar']}, {p['parameter']}, {p['kering_categorie']}, {p['windrichting']}, p{p['percentiel']}: {p.get('waarde')}")

# Parse hfreq
freq = parse_hfreq(base + r"\hfreq.txt")
print(f"\n=== FREQUENTIELIJN ({len(freq)} rows) ===")
for f in freq[:3]:
    print(f"  ws={f['waterstand_m_nap']}, freq={f['overschrijdingsfrequentie']}")

# Parse invoer
inv = parse_invoer_hyd(base + r"\invoer.hyd")
print(f"\n=== INVOER.HYD (selected) ===")
for k in ["LOCATIE", "RIVIER", "DBRVW", "VERSIE"]:
    print(f"  {k}: {inv.get(k)}")
