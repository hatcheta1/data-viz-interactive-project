#!/usr/bin/env python3
"""
Merge Chicago Public Schools (CPS) progress-report data with CRDC 2023-24 files,
assign each school to a Chicago community area, and compute mean/median stats.

Requirements:  pip install pandas geopandas shapely

Usage:
    python merge_cps_crdc.py --geojson community_areas.geojson
    (edit the CONFIG section below for file names / thresholds)

Outputs (in OUTPUT_DIR):
    merged_schools.csv                  one row per school (CPS + CRDC + community area)
    match_review.csv                    CRDC schools that could not be matched confidently,
                                        with the best-guess CPS school, for manual review
    summary_overall.csv                 mean / median / count for each metric, citywide
    summary_by_community_area.csv       same, per community area
    summary_by_school_type.csv          same, per CPS School_Type

IMPORTANT - how the merge works
    CRDC identifies schools by NCES IDs (COMBOKEY / SCHID). The CPS progress report
    uses CPS's own School_ID and has no NCES column, so the two files share NO key.
    Schools are therefore matched by NAME (fuzzy, one-to-one, high threshold).
    Low-confidence matches are NOT merged; they go to match_review.csv. Fix them by
    filling in CROSSWALK_CSV (columns: COMBOKEY, School_ID) and re-running; those rows
    override the fuzzy matcher.
"""
import argparse
import difflib
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)

# ----------------------------------------------------------------------------
# CONFIG
# ----------------------------------------------------------------------------
DATA_DIR = Path("data")
CPS_FILE = DATA_DIR / "cps_school_progress_reports.csv"

# topic -> CRDC csv. Add your other files here (missing files are skipped with a warning).
KNOWN_TOPICS = {"expulsions", "referrals_arrests", "corporal_punishment",
                "justice_facilities", "offenses", "restraints_seclusion"}

# Set True to leave justice-facility schools (CRDC SCH_JUST == "Yes") out of the mean/median tables.
# They're still in merged_schools.csv, flagged by the is_justice_facility_pct column.
EXCLUDE_JUSTICE_FACILITIES_FROM_STATS = False

CRDC_DATA_DIR = Path("data/crdc")
CRDC_FILES = {
    "expulsions": CRDC_DATA_DIR / "cps_expulsions.csv",
    "referrals_arrests": CRDC_DATA_DIR / "cps_referrals_and_arrests.csv",
    "corporal_punishment": CRDC_DATA_DIR / "cps_corporal_punishment.csv",
    "justice_facilities": CRDC_DATA_DIR / "cps_justice_facilities.csv",
    "offenses": CRDC_DATA_DIR / "cps_offenses.csv",
    "restraints_seclusion": CRDC_DATA_DIR / "cps_restraints_and_seclusion.csv",
}

OUTPUT_DIR = Path("data/school_output")
CROSSWALK_CSV = "crosswalk_override.csv"   # optional: COMBOKEY,School_ID
MATCH_THRESHOLD = 0.85                     # raise to be stricter, lower to merge more
KEEP_RAW_CRDC_COLUMNS = True               # False -> only IDs + derived metrics from CRDC

# Candidate property names for the community-area name in the GeoJSON
# (City of Chicago boundaries use "community").
COMMUNITY_NAME_PROPS = ["community", "COMMUNITY", "community_area", "COMMUNITY_AREA_NAME", "name", "NAME"]

# CPS columns to summarize. Columns that are constant across all schools (district-wide
# values copied onto every row, e.g. Student_Attendance_Avg_Pct) are auto-skipped.
CPS_METRICS = [
    "Chronic_Truancy_Pct",
    "Mobility_Rate_Pct",
    "Student_Attendance_Year_2_Pct",
    "Suspensions_Per_100_Students_Year_2_Pct",
    "Misconducts_To_Suspensions_Year_2_Pct",
    "Average_Length_Suspension_Year_2_Pct",      # string like "2.0 days" -> parsed to number
    "Graduation_4_Year_School_Pct_Year_2",
    "Graduation_5_Year_School_Pct_Year_2",
    "One_Year_Dropout_Rate_Year_2_Pct",
    "Freshmen_On_Track_School_Pct_Year_2",
    "College_Enrollment_School_Pct_Year_2",
    "College_Persistence_School_Pct_Year_2",
]

# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
ID_COLS = ["LEA_STATE", "LEA_STATE_NAME", "LEAID", "LEA_NAME", "SCHID", "SCH_NAME", "COMBOKEY", "SCH_JUST"]

_STOP = set("SCHOOL SCHOOLS SCH ELEM ELEMENTARY HS HIGH MIDDLE MS ES ACAD ACADEMY AC ACD CTR CENTER CT "
            "COMMUNITY COMM CHARTER CHARTERS CHARTR CHTR CHTRS CHRT CHRTR CHRTRS CMPS CMPUS CAMPUS ST "
            "NETWORK NETWRK NETRK THE OF AND PREP PREPARATORY COLLEGE COL SCHL CNTR CTRS".split())

_ABBREV = {"INTL": "INTERNATIONAL", "NTH": "NORTH", "DEV": "DEVELOPMENT", "INST": "INSTITUTE",
           "COMP": "COMPUTER", "SPEC": "SPECIALTY", "SCI": "SCIENCE", "TECH": "TECHNOLOGY"}


def tokens(s):
    s = str(s).upper().replace("&", " AND ")
    toks = [_ABBREV.get(t, t) for t in re.sub(r"[^A-Z0-9 ]", " ", s).split()]
    return [t for t in toks if t not in _STOP and len(t) > 1]


def level_of(s):
    """Rough school level from words in a CRDC school name (None if unclear)."""
    t = set(re.sub(r"[^A-Z0-9 ]", " ", str(s).upper()).split())
    if t & {"HIGH", "HS"}:
        return "HS"
    if t & {"MIDDLE", "MS"}:
        return "MS"
    if t & {"ELEM", "ELEMENTARY", "ES"}:
        return "ES"
    return None


def _tok_match(a, b):
    if a == b:
        return True
    if min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)):
        return True
    return len(a) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.85


def initials_of(s):
    return {w[0] for w in re.sub(r"[^A-Z0-9 ]", " ", str(s).upper()).split() if w}


def name_score(crdc_name, cps_tokens, crdc_level=None, cps_level=None, cps_short=(), cps_initials=None):
    """How well a CRDC name is contained in a CPS name (0-1). CRDC names are usually a
    shortened form of the CPS long name, so we ask: are all CRDC tokens found in the CPS name?
    Small bonus for the CPS name having few extra words; penalty if school level disagrees."""
    ta = tokens(crdc_name)
    if not ta or not cps_tokens:
        return 0.0
    hit = sum(any(_tok_match(a, b) for b in cps_tokens) for a in ta)
    contain = hit / len(ta)
    reverse = hit / len(cps_tokens)
    sc = 0.9 * contain + 0.1 * min(reverse, 1.0)
    # bonus when the CPS short name (usually the surname) is fully present in the CRDC name
    # single-letter initials in the CRDC name (e.g. "WARD J") must match a first letter in the CPS name
    singles = [w for w in re.sub(r"[^A-Z0-9 ]", " ", str(crdc_name).upper()).split() if len(w) == 1]
    if singles and cps_initials is not None and not all(w in cps_initials for w in singles):
        sc *= 0.6
    if cps_short and all(t in ta for t in cps_short):
        sc = min(1.0, sc + 0.08)
    if crdc_level and cps_level and crdc_level != cps_level and not (
            {crdc_level, cps_level} == {"MS", "ES"}):   # ES/MS often overlap (K-8)
        sc *= 0.6
    return sc


def cols_with(df, prefix):
    """Columns that start with prefix and end in _M/_F/_X (sex breakdown)."""
    return [c for c in df.columns if c.startswith(prefix) and c[-2:] in ("_M", "_F", "_X")]


def row_sum(df, cols):
    return df[cols].sum(axis=1, min_count=1) if cols else pd.Series(np.nan, index=df.index)


# ----------------------------------------------------------------------------
# 1. Load
# ----------------------------------------------------------------------------
def load_cps(path):
    df = pd.read_csv(path)
    df["Zip"] = df["Zip"].astype(str).str.replace(",", "", regex=False).str.zfill(5)
    for c in df.columns:
        if c.startswith("Average_Length_Suspension"):
            df[c] = pd.to_numeric(df[c].astype(str).str.extract(r"([\d.]+)")[0], errors="coerce")
    return df


def load_crdc(files):
    """Load every CRDC file, turn CRDC codes (-9, -10, ... = not reported / not applicable) into NaN,
    and merge them on COMBOKEY."""
    merged, loaded = None, {}
    for topic, path in files.items():
        if not Path(path).exists():
            print(f"[warn] CRDC file for '{topic}' not found ({path}) - skipped")
            continue
        df = pd.read_csv(path)
        num = df.select_dtypes("number").columns.difference(["LEAID", "SCHID", "COMBOKEY"])
        df[num] = df[num].where(df[num] >= 0)
        loaded[topic] = df
        if merged is None:
            merged = df.copy()
        else:
            extra = df.drop(columns=[c for c in ID_COLS if c != "COMBOKEY" and c in df.columns])
            overlap = set(extra.columns) & set(merged.columns) - {"COMBOKEY"}
            extra = extra.rename(columns={c: f"{c}__{topic}" for c in overlap})
            merged = merged.merge(extra, on="COMBOKEY", how="outer")
        print(f"[ok] {topic}: {len(df)} rows, {df.shape[1]} cols")
    if merged is None:
        raise SystemExit("No CRDC files found.")
    return merged, loaded


# ----------------------------------------------------------------------------
# 2. Derived CRDC metrics (counts of students per school)
# ----------------------------------------------------------------------------
def add_crdc_metrics(df):
    """Create school-level totals. Totals sum students without disabilities + IDEA students
    across sex categories (M/F/X). Section 504-only students are not in CRDC's TOT_ columns
    and are excluded. Suppressed cells (NaN) are skipped, so totals are lower bounds."""
    m = {}

    # Expulsions: with + without educational services. Zero-tolerance expulsions are an
    # overlapping subset, so they are reported separately and NOT added to the total.
    we = ["TOT_DISCWODIS_EXPWE_", "TOT_DISCWDIS_EXPWE_IDEA_"]
    woe = ["TOT_DISCWODIS_EXPWOE_", "TOT_DISCWDIS_EXPWOE_IDEA_"]
    zt = ["TOT_DISCWODIS_EXPZT_", "TOT_DISCWDIS_EXPZT_IDEA_"]
    get = lambda prefs: [c for p in prefs for c in cols_with(df, p)]
    if get(we):
        m["expulsions"] = row_sum(df, get(we) + get(woe))
        m["expulsions_zero_tolerance"] = row_sum(df, get(zt))
        bl = [c for p in ("SCH_DISCWODIS_EXPWE_BL_", "SCH_DISCWDIS_EXPWE_IDEA_BL_",
                          "SCH_DISCWODIS_EXPWOE_BL_", "SCH_DISCWDIS_EXPWOE_IDEA_BL_") for c in cols_with(df, p)]
        m["expulsions_black"] = row_sum(df, bl)

    # In the CRDC, a school that had none of something usually leaves the follow-up cells blank (-9,
    # a skip pattern) rather than writing 0. Blank-because-none must count as 0, otherwise every
    # per-school average is really "average among schools that did it".
    def ind_no(col):
        if col not in df.columns:
            return pd.Series(False, index=df.index)
        s = df[col].astype("string").str.strip().str.lower()
        return pd.Series((s == "no").fillna(False).to_numpy(), index=df.index)

    def zero_fill(keys, none_mask):
        for k in keys:
            if k in m:
                m[k] = m[k].mask(none_mask & m[k].isna(), 0)

    inst = lambda pref: row_sum(df, [c for c in (f"SCH_{pref}INSTANCES_{g}" for g in ("WODIS", "IDEA", "504")) if c in df])
    ref_inst, arr_inst = inst("REF"), inst("ARR")

    # Referrals to law enforcement and school-related arrests
    for key, pref in (("referrals_to_law_enforcement", "REF"), ("school_arrests", "ARR")):
        pre = [f"TOT_DISCWODIS_{pref}_", f"TOT_DISCWDIS_{pref}_IDEA_"]
        if get(pre):
            m[key] = row_sum(df, get(pre))
            bl = [c for p in (f"SCH_DISCWODIS_{pref}_BL_", f"SCH_DISCWDIS_{pref}_IDEA_BL_") for c in cols_with(df, p)]
            m[f"{key}_black"] = row_sum(df, bl)
            # arrests are only asked of schools that reported referrals, so 0 referrals => 0 arrests
            none = (ref_inst == 0) if pref == "REF" else ((ref_inst == 0) | (arr_inst == 0))
            zero_fill([key, f"{key}_black"], none)

    def yes_pct(col):
        """CRDC Yes/No indicator -> 100 / 0 (NaN if blank), so the column mean = % of schools."""
        if col not in df.columns:
            return None
        s = df[col].astype("string").str.strip().str.lower()
        out = pd.Series(np.nan, index=df.index)
        out[(s == "yes").fillna(False).to_numpy()] = 100.0
        out[(s == "no").fillna(False).to_numpy()] = 0.0
        return out

    def black_sum(prefixes):
        return row_sum(df, [c for p in prefixes for c in cols_with(df, p)])

    # ---- Corporal punishment -------------------------------------------------
    cp = ["TOT_DISCWODIS_CORP_", "TOT_DISCWDIS_CORP_IDEA_"]
    if get(cp):
        m["corporal_punishment_students"] = row_sum(df, get(cp))
        m["corporal_punishment_students_black"] = black_sum(("SCH_DISCWODIS_CORP_BL_", "SCH_DISCWDIS_CORP_IDEA_BL_"))
        m["corporal_punishment_instances"] = row_sum(df, [c for c in ("SCH_CORPINSTANCES_WODIS", "SCH_CORPINSTANCES_WDIS") if c in df])
        m["corporal_punishment_any_pct"] = yes_pct("SCH_CORP_IND")
        zero_fill(["corporal_punishment_students", "corporal_punishment_students_black", "corporal_punishment_instances"],
                  ind_no("SCH_CORP_IND") | (m["corporal_punishment_instances"] == 0))

    # ---- Restraint & seclusion ----------------------------------------------
    # *_students   = students subjected to it (non-IDEA + IDEA; a student restrained under more
    #                than one type is counted once per type, so don't add the types together)
    # *_instances  = number of incidents (students without disabilities + IDEA + Section 504)
    inst_cols = []
    for key, code in (("mechanical_restraint", "MECH"), ("physical_restraint", "PHYS"), ("seclusion", "SECL")):
        pre = [f"TOT_RS_NONIDEA_{code}_", f"TOT_RS_IDEA_{code}_"]
        if get(pre):
            m[f"{key}_students"] = row_sum(df, get(pre))
            m[f"{key}_students_black"] = black_sum((f"SCH_RS_NONIDEA_{code}_BL_", f"SCH_RS_IDEA_{code}_BL_"))
        ic = [c for c in (f"SCH_RSINSTANCES_{code}_{g}" for g in ("WODIS", "IDEA", "504")) if c in df]
        if ic:
            m[f"{key}_instances"] = row_sum(df, ic)
            inst_cols += ic
        used = yes_pct(f"SCH_{code}_IND")
        if used is not None:
            m[f"{key}_used_pct"] = used
        none = ind_no(f"SCH_{code}_IND")
        if f"{key}_instances" in m:
            none = none | (m[f"{key}_instances"] == 0)
        zero_fill([f"{key}_students", f"{key}_students_black", f"{key}_instances"], none)
    if inst_cols:
        m["restraint_seclusion_instances_total"] = row_sum(df, inst_cols)

    # ---- Offenses (incident counts, not students) -----------------------------
    groups = {
        "offense_attacks": ["ATTWW", "ATTWOW"],            # attacks with / without a weapon
        "offense_robberies": ["ROBWW", "ROBWOW"],          # robberies with / without a weapon
        "offense_threats": ["THRWW", "THRWOW"],            # threats of physical attack with / without a weapon
        "offense_rape_sexual_battery": ["RAPE", "BATT"],
        "offense_firearm_explosive_possession": ["POSSWX"],
    }
    violent_cols = []
    for key, suffixes in groups.items():
        cs = [f"SCH_OFFENSE_{s}" for s in suffixes if f"SCH_OFFENSE_{s}" in df]
        if cs:
            m[key] = row_sum(df, cs)
            if key != "offense_firearm_explosive_possession":
                violent_cols += cs
    if violent_cols:
        m["offense_violent_incidents_total"] = row_sum(df, violent_cols)
    for key, col in (("shooting_incidents", "SCH_SHOOTING_INS"), ("homicide_deaths", "SCH_DEATHSBY_HOM")):
        if col in df:
            m[key] = pd.to_numeric(df[col], errors="coerce")
    for key, col in (("firearm_use_any_pct", "SCH_FIREARM_IND"), ("homicide_any_pct", "SCH_HOMICIDE_IND")):
        s = yes_pct(col)
        if s is not None:
            m[key] = s

    # ---- Justice facilities ---------------------------------------------------
    jj = [c for c in df.columns if c.startswith("SCH_JJPART_")]
    if jj:
        m["justice_facility_students"] = row_sum(df, jj)
        m["justice_facility_students_over_90_days"] = row_sum(df, [c for c in jj if c.endswith(("91T180", "OV180"))])
    for key, col in (("justice_facility_school_year_days", "SCH_JJSYDAYS"),
                     ("justice_facility_hours_per_week", "SCH_JJHOURS")):
        if col in df:
            m[key] = pd.to_numeric(df[col], errors="coerce")
    s = yes_pct("SCH_JUST")
    if s is not None:
        m["is_justice_facility_pct"] = s

    return pd.DataFrame(m, index=df.index)


def add_fallback_metrics(df, loaded, existing):
    out = {}
    for topic, raw in loaded.items():
        if topic in KNOWN_TOPICS:     # handled by add_crdc_metrics
            continue
        tot = [c for c in raw.columns if c.startswith("TOT_")]
        if tot:
            s = raw[tot].sum(axis=1, min_count=1)
            out[f"{topic}_total_students"] = pd.Series(s.values, index=raw["COMBOKEY"]).reindex(df["COMBOKEY"]).values
            print(f"[info] {topic}: summed {len(tot)} TOT_ columns into {topic}_total_students - verify this is what you want")
        else:
            print(f"[warn] {topic}: no TOT_ columns found, no metric created. Add your own in CUSTOM_METRICS.")
    return pd.DataFrame(out, index=df.index)


# ----------------------------------------------------------------------------
# 3. Match CRDC schools to CPS schools by name
# ----------------------------------------------------------------------------
def match_schools(crdc, cps, crosswalk_path, threshold):
    c = crdc[["COMBOKEY", "SCH_NAME"]].dropna(subset=["COMBOKEY"]).drop_duplicates("COMBOKEY").copy()
    c["COMBOKEY"] = c["COMBOKEY"].astype("int64")
    cps_info = [(r.School_ID, tokens(f"{r.Short_Name} {r.Long_Name}"), r.Primary_Category, tokens(r.Short_Name), initials_of(r.Long_Name))
                for r in cps.itertuples()]
    cps_label = dict(zip(cps["School_ID"], cps["Long_Name"]))

    pairs = []
    for r in c.itertuples():
        lvl = level_of(r.SCH_NAME)
        for sid, toks, cl, short, ini in cps_info:
            sc = name_score(r.SCH_NAME, toks, lvl, cl, short, ini)
            if sc >= 0.5:
                pairs.append((sc, r.COMBOKEY, sid))
    pairs.sort(reverse=True)

    used_c, used_s, accepted = set(), set(), {}
    # manual overrides first
    if Path(crosswalk_path).exists():
        xw = pd.read_csv(crosswalk_path)
        xw = xw.rename(columns={"best_guess_School_ID": "School_ID"})   # review file can be pasted in directly
        xw = xw.dropna(subset=["COMBOKEY", "School_ID"])
        for r in xw.itertuples():
            accepted[int(r.COMBOKEY)] = (int(r.School_ID), 1.0, "manual")
            used_c.add(int(r.COMBOKEY)); used_s.add(int(r.School_ID))
        print(f"[ok] applied {len(xw)} manual crosswalk rows")
    # greedy one-to-one by descending score
    for sc, ck, sid in pairs:
        if sc < threshold:
            break
        if ck in used_c or sid in used_s:
            continue
        accepted[ck] = (sid, round(sc, 3), "fuzzy")
        used_c.add(ck); used_s.add(sid)

    # review file: best remaining guess for each unmatched CRDC school
    best = {}
    for sc, ck, sid in pairs:
        if ck not in used_c and ck not in best:
            best[ck] = (sid, sc)
    review = c[~c["COMBOKEY"].isin(used_c)].copy()
    review["best_guess_School_ID"] = review["COMBOKEY"].map(lambda k: best.get(k, (np.nan, np.nan))[0])
    review["best_guess_name"] = review["best_guess_School_ID"].map(cps_label)
    review["score"] = review["COMBOKEY"].map(lambda k: round(best.get(k, (np.nan, np.nan))[1], 3) if k in best else np.nan)
    review["guess_already_used"] = review["best_guess_School_ID"].isin(used_s)

    mt = pd.DataFrame([(k, v[0], v[1], v[2]) for k, v in accepted.items()],
                      columns=["COMBOKEY", "School_ID", "match_score", "match_method"])
    return mt, review.sort_values("score", ascending=False)


# ----------------------------------------------------------------------------
# 4. Community areas (spatial join)
# ----------------------------------------------------------------------------
def assign_community_area(df, geojson_path):
    import geopandas as gpd

    areas = gpd.read_file(geojson_path).to_crs(4326)
    name_col = next((c for c in COMMUNITY_NAME_PROPS if c in areas.columns), None)
    if name_col is None:
        raise SystemExit(f"Couldn't find a community-area name column. GeoJSON columns: {list(areas.columns)}. "
                         "Set COMMUNITY_NAME_PROPS at the top of the script.")
    areas = areas[[name_col, "geometry"]].rename(columns={name_col: "community_area"})
    areas["community_area"] = areas["community_area"].astype(str).str.title()

    has_xy = df["School_Latitude"].notna() & df["School_Longitude"].notna()
    pts = gpd.GeoDataFrame(df.loc[has_xy, ["School_ID"]].copy(),
                           geometry=gpd.points_from_xy(df.loc[has_xy, "School_Longitude"],
                                                       df.loc[has_xy, "School_Latitude"]), crs=4326)
    j = gpd.sjoin(pts, areas, how="left", predicate="within").drop_duplicates("School_ID")
    out = df.merge(j[["School_ID", "community_area"]], on="School_ID", how="left")
    miss = out["School_ID"].notna() & out["community_area"].isna() & out["School_Latitude"].notna()
    print(f"[ok] community area assigned for {out['community_area'].notna().sum()} schools; "
          f"{miss.sum()} CPS schools with coordinates fell outside every polygon")
    return out


# ----------------------------------------------------------------------------
# 5. Summary stats
# ----------------------------------------------------------------------------
def summarize(df, metrics, by=None):
    metrics = [m for m in metrics if m in df.columns]
    # drop district-wide constants and all-NaN columns
    keep = []
    for m in metrics:
        vals = pd.to_numeric(df[m], errors="coerce").dropna()
        if vals.empty:
            continue
        if vals.nunique() == 1 and by is None:
            print(f"[info] skipping '{m}': same value ({vals.iloc[0]}) for every school (district-wide figure or all zeros)")
            continue
        keep.append(m)
    data = df[([by] if by else []) + keep].copy()
    data[keep] = data[keep].apply(pd.to_numeric, errors="coerce")
    if by:
        g = data.groupby(by)[keep].agg(["mean", "median", "count"])
        g.columns = [f"{a}_{b}" for a, b in g.columns]
        g["n_schools"] = data.groupby(by).size()
        return g.round(2).reset_index()
    rows = [{"metric": m, "mean": data[m].mean(), "median": data[m].median(),
             "n_schools_with_data": data[m].count()} for m in keep]
    return pd.DataFrame(rows).round(2)


# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--geojson", required=True, help="Chicago community areas GeoJSON")
    args = ap.parse_args()
    OUTPUT_DIR.mkdir(exist_ok=True)

    cps = load_cps(CPS_FILE)
    crdc, loaded = load_crdc(CRDC_FILES)

    # derived metrics
    derived = pd.concat([add_crdc_metrics(crdc), add_fallback_metrics(crdc, loaded, None)], axis=1)
    # Black share (%) of every count that has a *_black companion
    for c in [c for c in derived.columns if c.endswith("_black")]:
        base = c[:-len("_black")]
        if base in derived:
            share = derived[c] / derived[base].where(derived[base] > 0) * 100
            # >100% only happens when suppressed cells make the total incomplete; treat as unknown
            derived[f"{base}_pct_black"] = share.where(share <= 100)
    crdc = pd.concat([crdc, derived], axis=1)
    crdc_metrics = list(derived.columns)
    if not KEEP_RAW_CRDC_COLUMNS:
        crdc = crdc[[c for c in ID_COLS if c in crdc.columns] + crdc_metrics]

    # match
    mt, review = match_schools(crdc, cps, CROSSWALK_CSV, MATCH_THRESHOLD)
    crdc["COMBOKEY"] = crdc["COMBOKEY"].astype("Int64")
    crdc = crdc.merge(mt, on="COMBOKEY", how="left")
    merged = cps.merge(crdc, on="School_ID", how="outer", indicator="match_status")
    merged["match_status"] = merged["match_status"].map(
        {"both": "matched", "left_only": "cps_only", "right_only": "crdc_only"})
    print(merged["match_status"].value_counts().to_string())

    merged = assign_community_area(merged, args.geojson)

    # outputs
    merged.to_csv(OUTPUT_DIR / "merged_schools.csv", index=False)
    review.to_csv(OUTPUT_DIR / "match_review.csv", index=False)

    metrics = CPS_METRICS + crdc_metrics
    stats_df = merged
    if EXCLUDE_JUSTICE_FACILITIES_FROM_STATS and "is_justice_facility_pct" in merged:
        stats_df = merged[merged["is_justice_facility_pct"] != 100]
        print(f"[info] excluded {len(merged) - len(stats_df)} justice-facility schools from summary stats")
    summarize(stats_df, metrics).to_csv(OUTPUT_DIR / "summary_overall.csv", index=False)
    summarize(stats_df.dropna(subset=["community_area"]), metrics, by="community_area") \
        .to_csv(OUTPUT_DIR / "summary_by_community_area.csv", index=False)
    summarize(stats_df, metrics, by="School_Type").to_csv(OUTPUT_DIR / "summary_by_school_type.csv", index=False)

    print("\n=== Citywide summary ===")
    print(summarize(stats_df, metrics).to_string(index=False))
    print(f"\nWrote files to {OUTPUT_DIR.resolve()}  (check match_review.csv: {len(review)} unmatched CRDC schools)")


if __name__ == "__main__":
    main()