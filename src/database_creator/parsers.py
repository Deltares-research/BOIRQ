"""
Parsers for Hydra-NL output files (uitvoer.html, hfreq.txt, invoer.hyd).
Extracts structured data from BOI calculation results.
"""
import re
from pathlib import Path


WIND_DIRECTIONS = [
    "NNO", "NO", "ONO", "O", "OZO", "ZO", "ZZO", "Z",
    "ZZW", "ZW", "WZW", "W", "WNW", "NW", "NNW", "N",
]


def _parse_float(s):
    """Parse a float from a string, returning None for '--' or empty."""
    s = s.strip()
    if not s or "--" in s or "-----" in s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_int(s):
    """Parse an int from a string, returning None for '--' or empty."""
    s = s.strip()
    if not s or s == "--":
        return None
    return int(s)


def _strip_html(text):
    """Remove HTML tags from text."""
    return re.sub(r"<[^>]+>", "", text)


# ---------------------------------------------------------------------------
# uitvoer.html parser
# ---------------------------------------------------------------------------

def parse_uitvoer_html(filepath):
    """
    Parse a Hydra-NL uitvoer.html file.

    Returns a dict with keys:
        metadata: dict of header fields
        waterstanden: list of {terugkeertijd_jaar, waterstand_m_nap}
        illustratiepunten: list of dicts (per return period × direction × barrier)
        hoofdillustratiepunten: list of dicts (per return period × barrier)
        percentielen: list of dicts (aggregate percentiles)
        percentielen_per_windrichting: list of dicts (conditional percentiles)
    """
    path = Path(filepath)
    text = path.read_text(encoding="iso-8859-1")
    clean = _strip_html(text)
    lines = clean.split("\n")

    result = {
        "metadata": _parse_metadata(lines),
        "waterstanden": _parse_waterstanden_table(lines),
        "illustratiepunten": [],
        "hoofdillustratiepunten": [],
        "percentielen": [],
        "percentielen_per_windrichting": [],
    }

    # Find all illustration point sections (T001_IP through T007_IP)
    _parse_all_illustratiepunten(lines, result)
    # Find all main illustration point sections (T001_IP_H through T007_IP_H)
    _parse_all_hoofdillustratiepunten(lines, result)
    # Find all percentile sections (T001_UITSPL through T007_UITSPL)
    _parse_all_percentielen(lines, result)
    # Find all per-wind-direction percentile sections
    _parse_all_percentielen_per_windrichting(lines, result)

    return result


def _parse_metadata(lines):
    """Extract metadata from the header portion of the file."""
    meta = {}
    patterns = {
        "hydra_nl_versie": r"Versienummer:\s*([\d.]+)",
        "gebruiker": r"Naam gebruiker\s*=\s*(.+)",
        "gebruikersmodus": r"Gebruikersmodus\s*=\s*(.+)",
        "datum_berekening": r"Datum berekening\s*=\s*(.+)",
        "invoerdatabase": r"Invoerdatabase\s*=\s*(.+)",
        "locatie": r"^Locatie\s*=\s*(.+)",
        "x_coordinaat": r"X-co.rdinaat\s*=\s*(\d+)",
        "y_coordinaat": r"Y-co.rdinaat\s*=\s*(\d+)",
        "berekeningstype": r"Berekeningstype\s*=\s*(.+)",
        "onz_verwachtingswaarde": r"Verwachtingswaarde onzekerheid waterstand\s*=\s*([\d.]+)",
        "onz_std_geopend": r"Standaarddeviatie onzekerheid waterstand geopende EPK\s*=\s*([\d.]+)",
        "onz_std_gesloten": r"Standaarddeviatie onzekerheid waterstand gesloten EPK\s*=\s*([\d.]+)",
        "onz_aantal_waarden": r"Aantal gebruikte waarden onzekerheid waterstand\s*=\s*(\d+)",
    }

    # Also extract BOI standard and zichtjaar
    boi_pattern = r"conform het (\w+) met zichtjaar (\d+)"
    rivier_pattern = r"statistische gegevens van de (\w+)"

    for line in lines[:40]:
        line = line.strip()
        for key, pattern in patterns.items():
            m = re.search(pattern, line)
            if m:
                val = m.group(1).strip()
                if key in ("x_coordinaat", "y_coordinaat", "onz_aantal_waarden"):
                    meta[key] = int(val)
                elif key in ("onz_verwachtingswaarde", "onz_std_geopend", "onz_std_gesloten"):
                    meta[key] = float(val)
                else:
                    meta[key] = val

        m = re.search(boi_pattern, line)
        if m:
            meta["boi_standaard"] = m.group(1)
            meta["zichtjaar"] = int(m.group(2))

        m = re.search(rivier_pattern, line)
        if m:
            meta["rivier"] = m.group(1)

    return meta


def _parse_waterstanden_table(lines):
    """Parse the return-period / water-level summary table."""
    waterstanden = []

    # Find the "Terugkeertijd       Waterstand" table
    in_table = False
    for line in lines:
        stripped = line.strip()
        if "Terugkeertijd" in stripped and "Waterstand" in stripped and "(jaren)" not in stripped:
            continue
        if "(jaren)" in stripped and "(m+NAP)" in stripped:
            in_table = True
            continue
        if in_table:
            if not stripped:
                break
            parts = stripped.split()
            if len(parts) == 2:
                try:
                    tt = int(parts[0])
                    ws = float(parts[1])
                    waterstanden.append({
                        "terugkeertijd_jaar": tt,
                        "waterstand_m_nap": ws,
                    })
                except ValueError:
                    break

    # Also parse the frequency results table at top for exceedance frequencies
    freq_results = []
    for line in lines:
        m = re.match(r"\s*1/\s*(\d+)\s+([\d.]+)\s+\(m\+NAP\)", line)
        if m:
            freq_results.append({
                "terugkeertijd_jaar": int(m.group(1)),
                "waterstand_m_nap": float(m.group(2)),
            })

    # Merge: use the waterstanden table (has more return periods including 30, 300)
    # but add overschrijdingsfrequentie from the freq_results
    freq_map = {r["terugkeertijd_jaar"]: r for r in freq_results}
    for ws in waterstanden:
        tt = ws["terugkeertijd_jaar"]
        ws["overschrijdingsfrequentie"] = 1.0 / tt

    return waterstanden


def _find_line_index(lines, pattern, start=0):
    """Find the index of the first line matching pattern after start."""
    for i in range(start, len(lines)):
        if re.search(pattern, lines[i]):
            return i
    return -1


def _parse_ip_table(lines, start_idx):
    """
    Parse a single illustration point table (Geopende or Gesloten).
    Returns list of dicts and the index after the table.
    """
    rows = []
    i = start_idx
    while i < len(lines):
        line = lines[i].strip()
        # Look for data rows: starts with a wind direction
        m = re.match(
            r"(NNO|NO|ONO|OZO|ZO|ZZO|ZZW|ZW|WZW|WNW|NNW|NW|N|O|Z|W)\s+\|",
            line,
        )
        if m:
            direction = m.group(1)
            # Split by |
            parts = [p.strip() for p in line.split("|")]
            # parts: [direction, zeews, q_rijn, --, windsn, waterst, ov_freq_whj, ov_freq_pct]
            if len(parts) >= 8:
                rows.append({
                    "windrichting": direction,
                    "zeewaterstand_m_nap": _parse_float(parts[1]),
                    "rijnafvoer_m3s": _parse_float(parts[2]),
                    "windsnelheid_ms": _parse_float(parts[4]),
                    "waterstand_m_nap": _parse_float(parts[5]),
                    "ov_freq_per_whj": _parse_float(parts[6]),
                    "ov_freq_pct": _parse_float(parts[7]),
                })
        if line.startswith("som") or (line.startswith("--") and "som" in lines[i + 1] if i + 1 < len(lines) else False):
            i += 1
            break
        if "som" in line and "|" in line:
            i += 1
            break
        i += 1
    return rows, i


def _parse_uncertainty_table(lines, start_idx):
    """
    Parse an uncertainty table following an IP table.
    Returns dict mapping windrichting -> {h_onz, f_hm0, f_tm10, f_tp}.
    """
    result = {}
    i = start_idx
    while i < len(lines):
        line = lines[i].strip()
        m = re.match(
            r"(NNO|NO|ONO|OZO|ZO|ZZO|ZZW|ZW|WZW|WNW|NNW|NW|N|O|Z|W)\s+\|",
            line,
        )
        if m:
            direction = m.group(1)
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 6:
                result[direction] = {
                    "onz_waterstand_m": _parse_float(parts[1]),
                    "onz_f_hm0": _parse_float(parts[2]),
                    "onz_f_tm10": _parse_float(parts[3]),
                    "onz_f_tp": _parse_float(parts[4]),
                }
        # End when we hit a blank line after data or a new section header
        if line == "" and result:
            break
        if line.startswith("Betekenis") or line.startswith("Gesloten") or line.startswith("Geopende"):
            break
        i += 1
    return result, i


def _parse_all_illustratiepunten(lines, result):
    """Parse all illustration point sections (T001_IP through T007_IP)."""
    i = 0
    while i < len(lines):
        # Find "Illustratiepunten bij waterstand X.XX (m+NAP) en terugkeertijd YYYY (jaar)"
        m_header = re.search(
            r"Illustratiepunten bij waterstand\s+([\d.]+)\s+\(m\+NAP\)\s+en terugkeertijd\s+([\d.E+]+)\s+\(jaar\)",
            lines[i],
        )
        if not m_header:
            # Also match scientific notation like "1.00E+05"
            m_header = re.search(
                r"Illustratiepunten bij waterstand\s+([\d.]+)\s+\(m\+NAP\)\s+en terugkeertijd\s+([\d.]+E[+\-]?\d+)\s+\(jaar\)",
                lines[i],
            )
        if m_header and "Hoofdillustratiepunten" not in lines[i]:
            waterstand = float(m_header.group(1))
            tt_str = m_header.group(2)
            terugkeertijd = int(float(tt_str))

            # Find "Geopende Europoortkering" table
            j = _find_line_index(lines, r"Geopende Europoortkering", i + 1)
            if j >= 0:
                ip_open, j = _parse_ip_table(lines, j + 1)
                # Parse uncertainty table after open IP
                onz_idx = _find_line_index(lines, r"Onzekerheidswaarden", j)
                if onz_idx >= 0 and onz_idx < j + 5:
                    onz_open, j = _parse_uncertainty_table(lines, onz_idx + 1)
                else:
                    onz_open = {}

                # Merge IP + uncertainty for open
                for row in ip_open:
                    wd = row["windrichting"]
                    onz = onz_open.get(wd, {})
                    result["illustratiepunten"].append({
                        "terugkeertijd_jaar": terugkeertijd,
                        "kering_status": "geopend",
                        **row,
                        **onz,
                    })

            # Find "Gesloten Europoortkering" table
            k = _find_line_index(lines, r"Gesloten Europoortkering", j if j >= 0 else i + 1)
            if k >= 0:
                ip_closed, k = _parse_ip_table(lines, k + 1)
                onz_idx = _find_line_index(lines, r"Onzekerheidswaarden", k)
                if onz_idx >= 0 and onz_idx < k + 5:
                    onz_closed, k = _parse_uncertainty_table(lines, onz_idx + 1)
                else:
                    onz_closed = {}

                for row in ip_closed:
                    wd = row["windrichting"]
                    onz = onz_closed.get(wd, {})
                    result["illustratiepunten"].append({
                        "terugkeertijd_jaar": terugkeertijd,
                        "kering_status": "gesloten",
                        **row,
                        **onz,
                    })

            i = k if k >= 0 else (j if j >= 0 else i + 1)
        else:
            i += 1


def _parse_all_hoofdillustratiepunten(lines, result):
    """Parse all main illustration point summary sections."""
    i = 0
    while i < len(lines):
        m = re.search(
            r"Hoofdillustratiepunten bij waterstand\s+([\d.]+)\s+\(m\+NAP\)\s+en terugkeertijd\s+([\d.E+]+)\s+\(jaar\)",
            lines[i],
        )
        if m:
            waterstand = float(m.group(1))
            terugkeertijd = int(float(m.group(2)))

            # Parse the structured block
            hip = _parse_hip_block(lines, i + 1, terugkeertijd, waterstand)
            result["hoofdillustratiepunten"].extend(hip)
            i += 10
        else:
            i += 1


def _parse_hip_block(lines, start, terugkeertijd, waterstand):
    """Parse a single Hoofdillustratiepunten block."""
    hips = []
    i = start

    # Look for the two-column table with Geopend | Gesloten
    bijdrage_open = None
    bijdrage_gesloten = None
    wr_open = None
    wr_gesloten = None
    wr_pct_open = None
    wr_pct_gesloten = None
    zws_open = None
    zws_gesloten = None
    q_open = None
    q_gesloten = None
    u_open = None
    u_gesloten = None
    onz_open = None
    onz_gesloten = None

    for j in range(i, min(i + 20, len(lines))):
        line = lines[j]

        # bijdrage pattern: "(bijdrage aan ov.freq XX.X%)"
        m_bijdrage = re.findall(r"bijdrage aan ov\.freq\s+([\d.]+)%", line)
        if m_bijdrage and len(m_bijdrage) == 2:
            bijdrage_open = float(m_bijdrage[0])
            bijdrage_gesloten = float(m_bijdrage[1])

        # windrichting pattern: "windrichting r (bijdrage aan ov.freq) | WNW   ( 26.8%)  | WNW   (  2.7%)"
        m_wr = re.search(r"windrichting.*\|\s*(\w+)\s+\(\s*([\d.]+)%\)\s*\|\s*(\w+)\s+\(\s*([\d.]+)%\)", line)
        if m_wr:
            wr_open = m_wr.group(1)
            wr_pct_open = float(m_wr.group(2))
            wr_gesloten = m_wr.group(3)
            wr_pct_gesloten = float(m_wr.group(4))

        # zeewaterstand pattern
        m_zws = re.search(r"zeewaterstand.*\|\s+([\d.]+)\s+\|\s+([\d.]+)", line)
        if m_zws:
            zws_open = float(m_zws.group(1))
            zws_gesloten = float(m_zws.group(2))

        # Rijnafvoer pattern
        m_q = re.search(r"Rijnafvoer.*\|\s+(\d+)\s+\|\s+(\d+)", line)
        if m_q:
            q_open = float(m_q.group(1))
            q_gesloten = float(m_q.group(2))

        # windsnelheid pattern
        m_u = re.search(r"windsnelheid.*\|\s+([\d.]+)\s+\|\s+([\d.]+)", line)
        if m_u:
            u_open = float(m_u.group(1))
            u_gesloten = float(m_u.group(2))

        # onzekerheid pattern
        m_onz = re.search(r"onz\.\s*lokale waterstand.*\|\s+([\d.]+)\s+\|\s+([\d.]+)", line)
        if m_onz:
            onz_open = float(m_onz.group(1))
            onz_gesloten = float(m_onz.group(2))

    if bijdrage_open is not None:
        hips.append({
            "terugkeertijd_jaar": terugkeertijd,
            "kering_status": "geopend",
            "bijdrage_ov_freq_pct": bijdrage_open,
            "windrichting": wr_open,
            "windrichting_bijdrage_pct": wr_pct_open,
            "zeewaterstand_m_nap": zws_open,
            "rijnafvoer_m3s": q_open,
            "windsnelheid_ms": u_open,
            "waterstand_m_nap": waterstand,
            "onz_waterstand_m": onz_open,
        })
        hips.append({
            "terugkeertijd_jaar": terugkeertijd,
            "kering_status": "gesloten",
            "bijdrage_ov_freq_pct": bijdrage_gesloten,
            "windrichting": wr_gesloten,
            "windrichting_bijdrage_pct": wr_pct_gesloten,
            "zeewaterstand_m_nap": zws_gesloten,
            "rijnafvoer_m3s": q_gesloten,
            "windsnelheid_ms": u_gesloten,
            "waterstand_m_nap": waterstand,
            "onz_waterstand_m": onz_gesloten,
        })

    return hips


def _parse_all_percentielen(lines, result):
    """Parse aggregate percentile tables (Rijnafvoer, zeewaterstand, windsnelheid)."""
    i = 0
    while i < len(lines):
        # Match "Percentielen van de Rijnafvoer (m³/s)" etc.
        m = re.search(r"Percentielen van de (Rijnafvoer|zeewaterstand|windsnelheid)", lines[i], re.IGNORECASE)
        if m:
            param_raw = m.group(1).lower()
            # Need to find the associated return period: scan backwards for "Terugkeertijd"
            tt = _find_return_period_backwards(lines, i)
            if tt is not None:
                rows, i = _parse_percentile_block(lines, i + 1)
                for row in rows:
                    result["percentielen"].append({
                        "terugkeertijd_jaar": tt,
                        "parameter": param_raw,
                        **row,
                    })
            else:
                i += 1
        else:
            i += 1


def _find_return_period_backwards(lines, idx):
    """Scan backwards to find the return period for a percentile section."""
    for j in range(idx, max(idx - 50, 0), -1):
        m = re.search(r"Terugkeertijd\s*=\s*([\d]+)\s", lines[j])
        if m:
            return int(m.group(1))
        # Also try scientific notation
        m = re.search(r"Terugkeertijd\s*=\s*([\d.]+E[+\-]?\d+)", lines[j])
        if m:
            return int(float(m.group(1)))
    return None


def _parse_percentile_block(lines, start):
    """
    Parse a percentile table with columns: percentiel | open+dicht | open | dicht
    Returns list of dicts and next line index.
    """
    rows = []
    i = start
    # Skip header lines
    while i < len(lines) and "percentiel" not in lines[i].lower() and "%" not in lines[i]:
        i += 1
    # Skip the header row
    if i < len(lines) and "percentiel" in lines[i].lower():
        i += 1
    # Skip separator
    while i < len(lines) and lines[i].strip().startswith("---"):
        i += 1

    while i < len(lines):
        line = lines[i].strip()
        if not line:
            break
        m = re.match(r"(\d+)%\s*\|\s*([\d.-]+)\s*\|\s*([\d.-]+)\s*\|\s*([\d.-]+)", line)
        if m:
            pct = int(m.group(1))
            for cat, val_str in [("open+dicht", m.group(2)), ("open", m.group(3)), ("dicht", m.group(4))]:
                rows.append({
                    "percentiel": pct,
                    "kering_categorie": cat,
                    "waarde": _parse_float(val_str),
                })
        else:
            break
        i += 1
    return rows, i


def _parse_all_percentielen_per_windrichting(lines, result):
    """Parse per-wind-direction percentile tables (zeewaterstand and windsnelheid)."""
    i = 0
    while i < len(lines):
        # Match section headers like:
        # "Zeewaterstandspercentielen (m+NAP) bij gegeven windrichting en onafhankelijk van de keringsituatie"
        # "Windsnelheidspercentielen (m/s) bij gegeven windrichting en een geopende Europoortkering"
        m = re.search(
            r"(Zeewaterstandspercentielen|Windsnelheidspercentielen).*bij gegeven windrichting en (onafhankelijk|een geopende|een gesloten)",
            lines[i],
        )
        if m:
            param = "zeewaterstand" if "Zeewaterstand" in m.group(1) else "windsnelheid"
            kering_raw = m.group(2)
            if "onafhankelijk" in kering_raw:
                kering = "onafhankelijk"
            elif "geopende" in kering_raw:
                kering = "geopend"
            else:
                kering = "gesloten"

            tt = _find_return_period_backwards(lines, i)
            if tt is not None:
                rows, i = _parse_wr_percentile_tables(lines, i + 1)
                for row in rows:
                    result["percentielen_per_windrichting"].append({
                        "terugkeertijd_jaar": tt,
                        "parameter": param,
                        "kering_categorie": kering,
                        **row,
                    })
            else:
                i += 1
        else:
            i += 1


def _parse_wr_percentile_tables(lines, start):
    """
    Parse the two sub-tables (first 8 wind directions, then next 8) of a
    per-wind-direction percentile section.
    """
    all_rows = []
    i = start
    tables_found = 0

    while tables_found < 2 and i < len(lines):
        # Find header row with wind directions: "          r |   NNO  ..."
        while i < len(lines):
            line = lines[i].strip()
            if re.match(r"^r\s*\|", line):
                break
            # Stop if we hit a new major section
            if re.search(r"percentielen|Locatie\s+=|Berekeningstype|Illustratiepunten|Hoofdillustratiepunten", line) and tables_found > 0:
                return all_rows, i
            i += 1

        if i >= len(lines):
            break

        # Parse wind direction names from header
        header = lines[i]
        dir_parts = [p.strip() for p in header.split("|")[1:]]
        directions = []
        for dp in dir_parts:
            dp_clean = dp.replace("-", "").strip()
            if dp_clean in WIND_DIRECTIONS:
                directions.append(dp_clean)
            else:
                directions.append(None)
        i += 1

        # Skip separator line
        while i < len(lines) and lines[i].strip().startswith("---"):
            i += 1

        # Parse percentage row
        percentages = {}
        if i < len(lines) and "percentage" in lines[i].lower():
            parts = [p.strip() for p in lines[i].split("|")[1:]]
            for col_idx, p in enumerate(parts):
                if col_idx < len(directions) and directions[col_idx]:
                    m_pct = re.search(r"([\d.]+)%", p)
                    if m_pct:
                        percentages[directions[col_idx]] = float(m_pct.group(1))
            i += 1

        # Skip separator
        while i < len(lines) and lines[i].strip().startswith("---"):
            i += 1

        # Parse data rows (5%, 10%, 25%, 50%, 75%, 90%, 95%)
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1
                break
            if line.startswith("---"):
                i += 1
                continue

            m = re.match(r"(\d+)%\s*\|", line)
            if m:
                pct_val = int(m.group(1))
                vals = [p.strip() for p in line.split("|")[1:]]
                for col_idx, val_str in enumerate(vals):
                    if col_idx < len(directions) and directions[col_idx]:
                        val = _parse_float(val_str)
                        all_rows.append({
                            "windrichting": directions[col_idx],
                            "windrichting_bijdrage_pct": percentages.get(directions[col_idx]),
                            "percentiel": pct_val,
                            "waarde": val,
                        })
                i += 1
            else:
                break

        tables_found += 1

    return all_rows, i


# ---------------------------------------------------------------------------
# hfreq.txt parser
# ---------------------------------------------------------------------------

def parse_hfreq(filepath):
    """
    Parse an hfreq.txt file.
    Returns list of {waterstand_m_nap, overschrijdingsfrequentie}.
    """
    path = Path(filepath)
    text = path.read_text(encoding="iso-8859-1")
    lines = text.strip().split("\n")

    result = []
    # First line is the count
    count = int(lines[0].strip())
    for line in lines[1:count + 1]:
        parts = line.strip().split()
        if len(parts) == 2:
            result.append({
                "waterstand_m_nap": float(parts[0]),
                "overschrijdingsfrequentie": float(parts[1]),
            })
    return result


# ---------------------------------------------------------------------------
# invoer.hyd parser
# ---------------------------------------------------------------------------

def parse_invoer_hyd(filepath):
    """
    Parse an invoer.hyd file for supplementary metadata.
    Returns dict with key parameters.
    """
    path = Path(filepath)
    text = path.read_text(encoding="iso-8859-1")
    lines = text.split("\n")

    result = {}
    for line in lines:
        line = line.strip()
        if line.startswith(";") or not line:
            continue
        if "=" in line:
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip("'")
            result[key] = val

    return result
