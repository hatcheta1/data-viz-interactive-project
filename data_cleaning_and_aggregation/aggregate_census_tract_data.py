import pandas as pd
import numpy as np
import geopandas as gpd
from pathlib import Path

DATA_DIR = Path("data")

OUTCOMES_CSV = DATA_DIR / "illinois_tract_outcomes.csv"
COVARIATES_CSV = DATA_DIR / "cook_county_tract_covariates.csv"

# Chicago Census tract and community areas, for aggregating data
TRACT_GEOJSON = DATA_DIR / "chicago_census_tracts.geojson"
TRACT_COLUMN = "tractce10"
GEOID_COLUMN = "geoid10"
COMMUNITY_AREA_GEOJSON = DATA_DIR / "chicago_community_areas.geojson"
COMMUNITY_AREA_ID_COLUMN = "area_numbe"
COMMUNITY_AREA_NAME_COLUMN = "community"
GEOMETRY = "geometry"

AREA_CRS = "EPSG:3435"

# Numbers in the Opportunity Atlas data that represent Illinois and Cook County
ILLINOIS = 17
COOK_COUNTY = 31

COUNT_COLUMNS = ['kid_hisp_male_n', 'kid_hisp_female_n', 'kid_white_male_n', 
                 'kid_white_female_n', 'kid_black_male_n', 'kid_black_female_n', 
                 'kid_natam_male_n', 'kid_natam_female_n', 'kid_asian_male_n', 
                 'kid_asian_female_n', 'kid_pooled_pooled_n', 'kid_pooled_male_n', 
                 'kid_pooled_female_n', 'kid_white_pooled_n', 'kid_black_pooled_n', 
                 'kid_asian_pooled_n', 'kid_hisp_pooled_n']

def match_tract_to_community_area():
    tracts = gpd.read_file(TRACT_GEOJSON)[[GEOID_COLUMN, TRACT_COLUMN, GEOMETRY]]
    community_areas = gpd.read_file(COMMUNITY_AREA_GEOJSON)[[COMMUNITY_AREA_ID_COLUMN, COMMUNITY_AREA_NAME_COLUMN, GEOMETRY]]

    tracts = tracts.to_crs(AREA_CRS)
    community_areas = community_areas.to_crs(AREA_CRS)
    tracts["tract_area"] = tracts.area

    intersecting_pieces = gpd.overlay(tracts, community_areas, how="intersection")
    intersecting_pieces["fraction_of_tract"] = intersecting_pieces.area / intersecting_pieces["tract_area"]
    # Drop small overlaps from boundary mismatch
    intersecting_pieces = intersecting_pieces[intersecting_pieces.fraction_of_tract > 0.01]

    matching_data = intersecting_pieces[[TRACT_COLUMN, GEOID_COLUMN, COMMUNITY_AREA_ID_COLUMN, COMMUNITY_AREA_NAME_COLUMN, "fraction_of_tract"]]
    matching_data.to_csv(DATA_DIR / "tract_to_community_area_matching.csv", index=False)

    return matching_data

def weighted_mean(
        community_area_data: pd.DataFrame, 
        value_columns, 
        weight_function):
    """..."""
    weighted_means = {}

    for col in value_columns:
        w = community_area_data["fraction_of_tract"] * community_area_data[weight_function(col)]
        usable = community_area_data[col].notna() & w.notna() & (w > 0)
        weighted_means[col] = (community_area_data.loc[usable, col] * w[usable]).sum() / w[usable].sum() if usable.any() else np.nan

    return pd.Series(weighted_means)

if __name__ == "__main__":
    outcomes = pd.read_csv(OUTCOMES_CSV, low_memory=False)
    outcomes = outcomes[(outcomes.state == ILLINOIS) & (outcomes.county == COOK_COUNTY)]

    covariates = pd.read_csv(COVARIATES_CSV, low_memory=False)

    tract_ca_matches = match_tract_to_community_area()
    tract_ca_matches[TRACT_COLUMN] = tract_ca_matches[TRACT_COLUMN].astype(int)

    # Calculate weighted means for outcomes
    # Outcome columns look like kfr_pooled_pooled_mean, with sample size kfr_pooled_pooled_n
    value_cols = [c for c in outcomes.columns if c.endswith("_mean")]
    weight_for = lambda col: col[: -len("_mean")] + "_n"
    value_cols = [c for c in value_cols if weight_for(c) in outcomes.columns]

    outcomes_merged = tract_ca_matches.merge(
        outcomes, 
        left_on=TRACT_COLUMN,
        right_on="tract",
        how="left")

    community_area_outcomes = (
        outcomes_merged.groupby([COMMUNITY_AREA_ID_COLUMN, COMMUNITY_AREA_NAME_COLUMN])
        .apply(lambda community_area_data: weighted_mean(community_area_data, value_cols, weight_for), include_groups=False)
        .reset_index()
    )

    # Find the community area sum of children
    # count_cols = [c for c in outcomes.columns if c.startswith("kid_") and c.endswith("_n")]

    merged_counts = tract_ca_matches.merge(
        outcomes[["tract"] + COUNT_COLUMNS], 
        left_on=TRACT_COLUMN, 
        right_on="tract",
        how="left")
    
    merged_counts[COUNT_COLUMNS] = merged_counts[COUNT_COLUMNS].mul(merged_counts["fraction_of_tract"], axis=0)

    community_area_counts = (
        merged_counts.groupby([COMMUNITY_AREA_ID_COLUMN, COMMUNITY_AREA_NAME_COLUMN])[COUNT_COLUMNS]
        .sum(min_count=1)
        .round(0)
        .reset_index()
    )

    community_area_outcomes_and_counts = pd.merge(
        community_area_outcomes,
        community_area_counts,
        on=[COMMUNITY_AREA_ID_COLUMN, COMMUNITY_AREA_NAME_COLUMN]
    )

    # TODO: Add the number of tracts in the community area for context
    # n_tracts = merged.groupby(COMMUNITY_AREA_ID_COLUMN).TRACT_COLUMN.nunique().rename("n_tracts")
    # community_area_outcomes = community_area_outcomes.merge(n_tracts, on=COMMUNITY_AREA_ID_COLUMN)
    community_area_outcomes_and_counts.to_csv(DATA_DIR / "opportunity_atlas_outcomes_by_community_area.csv", index=False)

    # # 4. Covariates: summary stats only (no neighborhood-level output needed)
    # # Restrict to tracts inside Chicago via the crosswalk so the stats describe the city.
    # chi_cov = cov.merge(crosswalk[["GEOID", "frac_of_tract"]].groupby("GEOID").sum().reset_index(),
    #                     on="GEOID", how="inner")

    # cov_cols = ["med_hhinc2016", "poor_share2010", "share_black2010", "frac_coll_plus2010"]  # pick yours
    # print(chi_cov[cov_cols].describe())

    # # This file has no population count, so these are tract-level (unweighted) statistics.
    # # To weight by population, approximate it: popdensity2010 * tract area (use tracts.tract_area).
    # chi_cov = chi_cov.merge(tracts[["GEOID", "tract_area"]], on="GEOID")
    # chi_cov["pop_est"] = chi_cov["popdensity2010"] * chi_cov["tract_area"] * chi_cov["frac_of_tract"]
    # # (convert tract_area to the same units as popdensity before trusting pop_est)