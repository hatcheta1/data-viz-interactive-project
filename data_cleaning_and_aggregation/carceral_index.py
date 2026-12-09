#!/usr/bin/env python3
"""
School-level "carceral index", rolled up to Chicago community areas.

Input : output/merged_schools.csv   (from merge_cps_crdc.py - re-run it first if you made it
                                     before the blank-means-zero fix)
Output: carceral_index_schools.csv            one row per school
        carceral_index_community_areas.csv    one row per community area

Method
------
1. Components: only things a school DOES to students in response to behavior (suspension,
   expulsion, police referral, arrest, restraint, seclusion, corporal punishment). Truancy,
   attendance, graduation and reported offenses are outcomes or student behavior, so they are
   left out.
2. Each school gets a percentile rank (0-100) on each component, compared with its PEER GROUP
   (elementary vs. high schools by default). The CRDC files have no enrollment, so counts are per
   school, and high schools would otherwise outrank elementary schools just for being bigger.
   Ties at the lowest value score 0, so a school with no arrests scores 0 on arrests.
3. Components are averaged within three dimensions (exclusionary discipline, policing, physical
   control), then the dimensions are averaged (equal weights by default).
4. School index = weighted mean of its available dimensions (0-100); index_10 = index / 10.
5. Community area index = MEAN of its schools' indexes (median also reported).

READ THIS
 * The index is relative: 70 means "more punitive than about 70% of its peer schools", not
   "70% punitive". An area's number is the average of that.
 * Rare practices (arrests, restraint) are mostly zero. A school with even one arrest outranks all
   the zero schools, so for those components the index is more sensitive to whether a practice is
   used than to how heavily. That is a property of percentile ranking.
 * Some schools (many charters) have no CPS suspension data. Their exclusionary-discipline
   dimension is left out and the index uses the other dimensions; `n_dimensions_used` and
   `has_all_dimensions` flag these, and the area file reports the average over complete schools
   only as a robustness check.
"""
import argparse

import numpy as np
import pandas as pd
from pathlib import Path

# ----------------------------------------------------------------------------
# CONFIG
# ----------------------------------------------------------------------------
DATA_DIR = Path("data")

IN_CSV = DATA_DIR / "school_output/merged_schools.csv"
OUT_SCHOOLS = DATA_DIR / "carceral_index/carceral_index_schools.csv"
OUT_AREAS = DATA_DIR / "carceral_index/carceral_index_community_areas.csv"

DIMENSIONS = {
    "exclusionary_discipline": [
        "Suspensions_Per_100_Students_Year_2_Pct",
        "Misconducts_To_Suspensions_Year_2_Pct",
        "Average_Length_Suspension_Year_2_Pct",
        "expulsions",
    ],
    "policing": [
        "referrals_to_law_enforcement",
        "school_arrests",
    ],
    "physical_control": [
        "physical_restraint_instances",
        "mechanical_restraint_instances",
        "seclusion_instances",
        "corporal_punishment_instances",
    ],
}
DIM_WEIGHTS = {d: 1.0 for d in DIMENSIONS}

PEER_COL = "Primary_Category"           # rank schools within this group; None = whole city at once
PEER_MAP = {"MS": "ES"}                 # only 8 middle schools - rank them with elementary schools
MIN_PEER_GROUP = 30                     # smaller groups are pooled into the citywide ranking

MIN_COMPONENT_SHARE = 0.5   # a dimension counts only if at least this share of its components has data
MIN_DIMENSIONS = 2          # a school needs at least this many dimensions to get an index
MIN_AREAS_NONZERO = 5       # drop components that are non-zero for fewer than this many schools
MIN_SCHOOLS_SCORED = 3      # community areas with fewer scored schools get no area index
EXCLUDE_JUSTICE_FACILITIES = True   # juvenile-justice schools aren't comparable to regular schools


def percentile_rank(s):
    """0-100; the lowest value (and ties at it) = 0, the highest = 100."""
    n = s.notna().sum()
    if n < 2:
        return pd.Series(np.nan, index=s.index)
    return (s.rank(method="min") - 1) / (n - 1) * 100


def score(df, peers, usable):
    """Return (component percentiles, dimension scores, index) for each school."""
    comp = pd.DataFrame(index=df.index)
    for dim, ms in usable.items():
        for m in ms:
            if peers is None:
                comp[m] = percentile_rank(df[m])
            else:
                comp[m] = df.groupby(peers, group_keys=False)[m].transform(percentile_rank)

    dims = pd.DataFrame(index=df.index)
    for dim, ms in usable.items():
        share = comp[ms].notna().mean(axis=1)
        dims[dim] = comp[ms].mean(axis=1).where(share >= MIN_COMPONENT_SHARE)

    w = pd.Series({d: DIM_WEIGHTS[d] for d in dims.columns})
    avail = dims.notna()
    index = (dims.fillna(0) * w).sum(axis=1) / (avail * w).sum(axis=1).replace(0, np.nan)
    index = index.where(avail.sum(axis=1) >= MIN_DIMENSIONS)
    return comp, dims, index


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=IN_CSV)
    args = ap.parse_args()

    df = pd.read_csv(args.input, low_memory=False)
    n0 = len(df)
    df = df[(df["match_status"] == "matched") & df["community_area"].notna()].copy()
    print(f"{len(df)} of {n0} rows are schools matched across CPS + CRDC and placed in a community area")
    if EXCLUDE_JUSTICE_FACILITIES and "is_justice_facility_pct" in df:
        j = df["is_justice_facility_pct"] == 100
        print(f"excluding {j.sum()} justice-facility schools")
        df = df[~j].copy()
    df = df.reset_index(drop=True)

    # components that exist and carry signal
    usable = {d: [] for d in DIMENSIONS}
    for dim, ms in DIMENSIONS.items():
        for m in ms:
            if m not in df.columns:
                print(f"[skip] {m}: not in the input file")
            elif (df[m].fillna(0) != 0).sum() < MIN_AREAS_NONZERO:
                print(f"[skip] {m}: non-zero for fewer than {MIN_AREAS_NONZERO} schools, not informative")
            else:
                usable[dim].append(m)
    usable = {d: ms for d, ms in usable.items() if ms}
    print("components used:", usable)

    # peer groups
    peers = None
    if PEER_COL and PEER_COL in df.columns:
        peers = df[PEER_COL].replace(PEER_MAP)
        sizes = peers.value_counts()
        small = sizes[sizes < MIN_PEER_GROUP].index
        peers = peers.where(~peers.isin(small), "ALL")     # tiny groups ranked together
        print("peer groups:", peers.value_counts().to_dict())

    comp, dims, index = score(df, peers, usable)
    _, _, index_city = score(df, None, usable)             # for the sensitivity check below

    keep = [c for c in ("School_ID", "COMBOKEY", "Long_Name", "SCH_NAME", "School_Type", "Primary_Category",
                        "community_area") if c in df.columns]
    out = df[keep].copy()
    out["peer_group"] = peers if peers is not None else "ALL"
    out["carceral_index_100"] = index.round(1)
    out["carceral_index_10"] = (index / 10).round(2)
    out["n_dimensions_used"] = dims.notna().sum(axis=1)
    out["has_all_dimensions"] = out["n_dimensions_used"] == len(usable)
    for d in dims.columns:
        out[f"dim_{d}"] = dims[d].round(1)
    for m in comp.columns:
        out[f"pct_{m}"] = comp[m].round(1)
    out = out.sort_values("carceral_index_100", ascending=False)
    out.to_csv(OUT_SCHOOLS, index=False)

    # ---- roll up to community areas -------------------------------------------
    scored = out.dropna(subset=["carceral_index_100"])
    g = scored.groupby("community_area")
    area = pd.DataFrame({
        "n_schools_scored": g.size(),
        "carceral_index_100": g["carceral_index_100"].mean(),
        "carceral_index_median_100": g["carceral_index_100"].median(),
        "share_schools_with_all_dimensions": g["has_all_dimensions"].mean(),
    })
    full = scored[scored["has_all_dimensions"]].groupby("community_area")["carceral_index_100"]
    area["index_complete_schools_only"] = full.mean()
    for d in dims.columns:
        area[f"dim_{d}"] = g[f"dim_{d}"].mean()
    area = area[area["n_schools_scored"] >= MIN_SCHOOLS_SCORED].copy()
    area["carceral_index_10"] = area["carceral_index_100"] / 10
    area["rank_1_is_highest"] = area["carceral_index_100"].rank(ascending=False, method="min")
    dcols = [f"dim_{d}" for d in dims.columns]
    area["main_driver"] = area[dcols].idxmax(axis=1).str.replace("dim_", "", regex=False)
    area = area.round(2).sort_values("carceral_index_100", ascending=False).reset_index()
    area.to_csv(OUT_AREAS, index=False)

    # ---- sanity checks --------------------------------------------------------
    alt = (out.assign(alt=index_city.reindex(df.index).values)
              .dropna(subset=["alt"]).groupby("community_area")["alt"].mean())
    both = area.set_index("community_area")["carceral_index_100"].to_frame().join(alt).dropna()
    print(f"\nSchools scored: {len(scored)} ({scored['has_all_dimensions'].mean():.0%} with all dimensions)")
    print(f"Spearman, area index vs. same index ranked citywide instead of within peers: "
          f"{both.corr(method='spearman').iloc[0, 1]:.2f}")
    c = area[["carceral_index_100", "index_complete_schools_only"]].corr(method="spearman").iloc[0, 1]
    print(f"Spearman, all scored schools vs. complete-schools-only area index: {c:.2f}")
    cols = ["community_area", "n_schools_scored", "carceral_index_100", "main_driver"]
    print(f"\nHighest areas:\n{area.head(5)[cols].to_string(index=False)}")
    print(f"\nLowest areas:\n{area.tail(5)[cols].to_string(index=False)}")
    print(f"\nWrote {OUT_SCHOOLS} ({len(out)} schools) and {OUT_AREAS} ({len(area)} areas)")


if __name__ == "__main__":
    main()