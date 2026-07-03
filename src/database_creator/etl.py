"""
ETL pipeline: parse all Hydra-NL output files and load into SQLite database.
"""
import sys
import time
from pathlib import Path

from database_creator.parsers import parse_uitvoer_html, parse_hfreq, parse_invoer_hyd
from database_creator.database import create_database


def find_location_folders(base_dir):
    """Find all as_* location folders under base_dir."""
    base = Path(base_dir)
    folders = sorted([
        d for d in base.iterdir()
        if d.is_dir() and d.name.startswith("as_")
    ])
    return folders


def insert_dataset(conn, metadata, dataset_name, bron_database):
    """Insert a dataset record and return its ID."""
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO datasets (naam, hydra_nl_versie, boi_standaard, zichtjaar, rivier, bron_database)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        dataset_name,
        metadata.get("hydra_nl_versie"),
        metadata.get("boi_standaard"),
        metadata.get("zichtjaar"),
        metadata.get("rivier"),
        bron_database,
    ))
    return cur.lastrowid


def insert_locatie(conn, dataset_id, metadata):
    """Insert a location record and return its ID."""
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO locaties (
            dataset_id, locatie_code, x_coordinaat, y_coordinaat,
            gebruiker, gebruikersmodus, datum_berekening, berekeningstype,
            onz_verwachtingswaarde, onz_std_geopend, onz_std_gesloten, onz_aantal_waarden
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        dataset_id,
        metadata.get("locatie"),
        metadata.get("x_coordinaat"),
        metadata.get("y_coordinaat"),
        metadata.get("gebruiker"),
        metadata.get("gebruikersmodus"),
        metadata.get("datum_berekening"),
        metadata.get("berekeningstype"),
        metadata.get("onz_verwachtingswaarde"),
        metadata.get("onz_std_geopend"),
        metadata.get("onz_std_gesloten"),
        metadata.get("onz_aantal_waarden"),
    ))
    return cur.lastrowid


def insert_waterstanden(conn, locatie_id, waterstanden):
    """Insert water level records."""
    conn.executemany("""
        INSERT INTO waterstanden (locatie_id, terugkeertijd_jaar, waterstand_m_nap, overschrijdingsfrequentie)
        VALUES (?, ?, ?, ?)
    """, [
        (locatie_id, w["terugkeertijd_jaar"], w["waterstand_m_nap"], w.get("overschrijdingsfrequentie"))
        for w in waterstanden
    ])


def insert_illustratiepunten(conn, locatie_id, ips):
    """Insert illustration point records."""
    conn.executemany("""
        INSERT INTO illustratiepunten (
            locatie_id, terugkeertijd_jaar, windrichting, kering_status,
            zeewaterstand_m_nap, rijnafvoer_m3s, windsnelheid_ms, waterstand_m_nap,
            ov_freq_per_whj, ov_freq_pct,
            onz_waterstand_m, onz_f_hm0, onz_f_tm10, onz_f_tp
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (
            locatie_id, ip["terugkeertijd_jaar"], ip["windrichting"], ip["kering_status"],
            ip.get("zeewaterstand_m_nap"), ip.get("rijnafvoer_m3s"),
            ip.get("windsnelheid_ms"), ip.get("waterstand_m_nap"),
            ip.get("ov_freq_per_whj"), ip.get("ov_freq_pct"),
            ip.get("onz_waterstand_m"), ip.get("onz_f_hm0"),
            ip.get("onz_f_tm10"), ip.get("onz_f_tp"),
        )
        for ip in ips
    ])


def insert_hoofdillustratiepunten(conn, locatie_id, hips):
    """Insert main illustration point records."""
    conn.executemany("""
        INSERT INTO hoofdillustratiepunten (
            locatie_id, terugkeertijd_jaar, kering_status,
            bijdrage_ov_freq_pct, windrichting, windrichting_bijdrage_pct,
            zeewaterstand_m_nap, rijnafvoer_m3s, windsnelheid_ms,
            waterstand_m_nap, onz_waterstand_m
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (
            locatie_id, h["terugkeertijd_jaar"], h["kering_status"],
            h.get("bijdrage_ov_freq_pct"), h.get("windrichting"),
            h.get("windrichting_bijdrage_pct"),
            h.get("zeewaterstand_m_nap"), h.get("rijnafvoer_m3s"),
            h.get("windsnelheid_ms"), h.get("waterstand_m_nap"),
            h.get("onz_waterstand_m"),
        )
        for h in hips
    ])


def insert_percentielen(conn, locatie_id, pcts):
    """Insert percentile records."""
    conn.executemany("""
        INSERT INTO percentielen (
            locatie_id, terugkeertijd_jaar, parameter, percentiel, kering_categorie, waarde
        ) VALUES (?, ?, ?, ?, ?, ?)
    """, [
        (locatie_id, p["terugkeertijd_jaar"], p["parameter"], p["percentiel"],
         p["kering_categorie"], p.get("waarde"))
        for p in pcts
    ])


def insert_percentielen_per_windrichting(conn, locatie_id, pwrs):
    """Insert per-wind-direction percentile records."""
    conn.executemany("""
        INSERT INTO percentielen_per_windrichting (
            locatie_id, terugkeertijd_jaar, parameter, kering_categorie,
            windrichting, windrichting_bijdrage_pct, percentiel, waarde
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (locatie_id, p["terugkeertijd_jaar"], p["parameter"], p["kering_categorie"],
         p["windrichting"], p.get("windrichting_bijdrage_pct"),
         p["percentiel"], p.get("waarde"))
        for p in pwrs
    ])


def insert_frequentielijn(conn, locatie_id, freq_data):
    """Insert frequency line records."""
    conn.executemany("""
        INSERT INTO frequentielijn (locatie_id, waterstand_m_nap, overschrijdingsfrequentie)
        VALUES (?, ?, ?)
    """, [
        (locatie_id, f["waterstand_m_nap"], f["overschrijdingsfrequentie"])
        for f in freq_data
    ])


def process_location(conn, dataset_id, folder_path):
    """Process a single location folder: parse all files and insert into DB."""
    ws_dir = folder_path / "Berekeningen" / "ws"
    uitvoer_path = ws_dir / "uitvoer.html"
    hfreq_path = ws_dir / "hfreq.txt"
    invoer_path = ws_dir / "invoer.hyd"

    if not uitvoer_path.exists():
        print(f"  SKIP {folder_path.name}: no uitvoer.html")
        return None

    # Parse all files
    parsed = parse_uitvoer_html(uitvoer_path)
    metadata = parsed["metadata"]

    # Insert location
    locatie_id = insert_locatie(conn, dataset_id, metadata)

    # Insert waterstanden
    insert_waterstanden(conn, locatie_id, parsed["waterstanden"])

    # Insert illustratiepunten
    insert_illustratiepunten(conn, locatie_id, parsed["illustratiepunten"])

    # Insert hoofdillustratiepunten
    insert_hoofdillustratiepunten(conn, locatie_id, parsed["hoofdillustratiepunten"])

    # Insert percentielen
    insert_percentielen(conn, locatie_id, parsed["percentielen"])

    # Insert percentielen per windrichting
    insert_percentielen_per_windrichting(conn, locatie_id, parsed["percentielen_per_windrichting"])

    # Parse and insert hfreq
    if hfreq_path.exists():
        freq_data = parse_hfreq(hfreq_path)
        insert_frequentielijn(conn, locatie_id, freq_data)

    return locatie_id


def run_etl(data_dir, db_path):
    """Run the full ETL pipeline."""
    data_dir = Path(data_dir)
    db_path = Path(db_path)

    # Derive dataset name from directory
    dataset_name = data_dir.name

    # Find location folders
    folders = find_location_folders(data_dir)
    print(f"Found {len(folders)} location folders in {data_dir}")

    if not folders:
        print("No location folders found. Exiting.")
        return

    # Get metadata from first location for dataset-level info
    first_ws = folders[0] / "Berekeningen" / "ws"
    first_parsed = parse_uitvoer_html(first_ws / "uitvoer.html")
    first_meta = first_parsed["metadata"]

    # Check for source database
    bron_db = None
    invoer_path = first_ws / "invoer.hyd"
    if invoer_path.exists():
        invoer_data = parse_invoer_hyd(invoer_path)
        bron_db = invoer_data.get("DBRVW")

    # Create database
    conn = create_database(db_path)

    # Insert dataset
    dataset_id = insert_dataset(conn, first_meta, dataset_name, bron_db)
    print(f"Created dataset: {dataset_name} (id={dataset_id})")

    # Process all locations
    t0 = time.time()
    success = 0
    errors = []

    for idx, folder in enumerate(folders):
        try:
            loc_id = process_location(conn, dataset_id, folder)
            if loc_id is not None:
                success += 1
        except Exception as e:
            errors.append((folder.name, str(e)))
            print(f"  ERROR {folder.name}: {e}")

        if (idx + 1) % 50 == 0:
            conn.commit()
            elapsed = time.time() - t0
            print(f"  Processed {idx + 1}/{len(folders)} ({elapsed:.1f}s)")

    conn.commit()
    elapsed = time.time() - t0

    # Print summary
    print(f"\nETL complete in {elapsed:.1f}s")
    print(f"  Locations processed: {success}/{len(folders)}")
    if errors:
        print(f"  Errors: {len(errors)}")
        for name, err in errors[:10]:
            print(f"    {name}: {err}")

    # Print row counts
    cur = conn.cursor()
    for table in ["datasets", "locaties", "waterstanden", "illustratiepunten",
                   "hoofdillustratiepunten", "percentielen",
                   "percentielen_per_windrichting", "frequentielijn"]:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        count = cur.fetchone()[0]
        print(f"  {table}: {count} rows")

    conn.close()
    print(f"\nDatabase saved to: {db_path}")


if __name__ == "__main__":
    base = Path(__file__).parent.parent
    data_dir = base / "data" / "testset VOW AI BER" / "B2035_Benedenrijn_aslocaties_v01bs"
    db_path = base / "data" / "boi_output.sqlite"

    if len(sys.argv) > 1:
        data_dir = Path(sys.argv[1])
    if len(sys.argv) > 2:
        db_path = Path(sys.argv[2])

    run_etl(data_dir, db_path)
