"""
SQLite database schema creation for BOI hydraulic data.
"""
import sqlite3
from pathlib import Path


def create_database(db_path):
    """Create the BOI output database with all tables and indices."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    cur = conn.cursor()

    cur.executescript("""
        CREATE TABLE IF NOT EXISTS datasets (
            dataset_id INTEGER PRIMARY KEY AUTOINCREMENT,
            naam TEXT NOT NULL,
            hydra_nl_versie TEXT,
            boi_standaard TEXT,
            zichtjaar INTEGER,
            rivier TEXT,
            bron_database TEXT
        );

        CREATE TABLE IF NOT EXISTS locaties (
            locatie_id INTEGER PRIMARY KEY AUTOINCREMENT,
            dataset_id INTEGER NOT NULL REFERENCES datasets(dataset_id),
            locatie_code TEXT NOT NULL,
            x_coordinaat INTEGER,
            y_coordinaat INTEGER,
            gebruiker TEXT,
            gebruikersmodus TEXT,
            datum_berekening TEXT,
            berekeningstype TEXT,
            onz_verwachtingswaarde REAL,
            onz_std_geopend REAL,
            onz_std_gesloten REAL,
            onz_aantal_waarden INTEGER,
            UNIQUE(dataset_id, locatie_code)
        );

        CREATE TABLE IF NOT EXISTS waterstanden (
            waterstand_id INTEGER PRIMARY KEY AUTOINCREMENT,
            locatie_id INTEGER NOT NULL REFERENCES locaties(locatie_id),
            terugkeertijd_jaar INTEGER NOT NULL,
            waterstand_m_nap REAL NOT NULL,
            overschrijdingsfrequentie REAL
        );

        CREATE TABLE IF NOT EXISTS illustratiepunten (
            ip_id INTEGER PRIMARY KEY AUTOINCREMENT,
            locatie_id INTEGER NOT NULL REFERENCES locaties(locatie_id),
            terugkeertijd_jaar INTEGER NOT NULL,
            windrichting TEXT NOT NULL,
            kering_status TEXT NOT NULL,
            zeewaterstand_m_nap REAL,
            rijnafvoer_m3s REAL,
            windsnelheid_ms REAL,
            waterstand_m_nap REAL,
            ov_freq_per_whj REAL,
            ov_freq_pct REAL,
            onz_waterstand_m REAL,
            onz_f_hm0 REAL,
            onz_f_tm10 REAL,
            onz_f_tp REAL
        );

        CREATE TABLE IF NOT EXISTS hoofdillustratiepunten (
            hip_id INTEGER PRIMARY KEY AUTOINCREMENT,
            locatie_id INTEGER NOT NULL REFERENCES locaties(locatie_id),
            terugkeertijd_jaar INTEGER NOT NULL,
            kering_status TEXT NOT NULL,
            bijdrage_ov_freq_pct REAL,
            windrichting TEXT,
            windrichting_bijdrage_pct REAL,
            zeewaterstand_m_nap REAL,
            rijnafvoer_m3s REAL,
            windsnelheid_ms REAL,
            waterstand_m_nap REAL,
            onz_waterstand_m REAL
        );

        CREATE TABLE IF NOT EXISTS percentielen (
            percentiel_id INTEGER PRIMARY KEY AUTOINCREMENT,
            locatie_id INTEGER NOT NULL REFERENCES locaties(locatie_id),
            terugkeertijd_jaar INTEGER NOT NULL,
            parameter TEXT NOT NULL,
            percentiel INTEGER NOT NULL,
            kering_categorie TEXT NOT NULL,
            waarde REAL
        );

        CREATE TABLE IF NOT EXISTS percentielen_per_windrichting (
            pwr_id INTEGER PRIMARY KEY AUTOINCREMENT,
            locatie_id INTEGER NOT NULL REFERENCES locaties(locatie_id),
            terugkeertijd_jaar INTEGER NOT NULL,
            parameter TEXT NOT NULL,
            kering_categorie TEXT NOT NULL,
            windrichting TEXT NOT NULL,
            windrichting_bijdrage_pct REAL,
            percentiel INTEGER NOT NULL,
            waarde REAL
        );

        CREATE TABLE IF NOT EXISTS frequentielijn (
            freq_id INTEGER PRIMARY KEY AUTOINCREMENT,
            locatie_id INTEGER NOT NULL REFERENCES locaties(locatie_id),
            waterstand_m_nap REAL NOT NULL,
            overschrijdingsfrequentie REAL NOT NULL
        );

        -- Indices for common query patterns
        CREATE INDEX IF NOT EXISTS idx_locaties_code ON locaties(locatie_code);
        CREATE INDEX IF NOT EXISTS idx_waterstanden_loc_tt ON waterstanden(locatie_id, terugkeertijd_jaar);
        CREATE INDEX IF NOT EXISTS idx_ip_loc_tt_wr_ks ON illustratiepunten(locatie_id, terugkeertijd_jaar, windrichting, kering_status);
        CREATE INDEX IF NOT EXISTS idx_ip_windsnelheid ON illustratiepunten(windsnelheid_ms);
        CREATE INDEX IF NOT EXISTS idx_hip_loc_tt ON hoofdillustratiepunten(locatie_id, terugkeertijd_jaar);
        CREATE INDEX IF NOT EXISTS idx_pct_loc_tt_param ON percentielen(locatie_id, terugkeertijd_jaar, parameter);
        CREATE INDEX IF NOT EXISTS idx_pwr_loc_tt_param ON percentielen_per_windrichting(locatie_id, terugkeertijd_jaar, parameter);
        CREATE INDEX IF NOT EXISTS idx_freq_loc ON frequentielijn(locatie_id);
    """)

    conn.commit()
    return conn
