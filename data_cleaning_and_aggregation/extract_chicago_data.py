import pandas as pd
from pathlib import Path

# Numbers in the Opportunity Atlas data that represent Illinois and Cook County
ILLINOIS = 17
COOK_COUNTY = 31

CRDC_DATA_DIR = Path("data/crdc")
CPS = "City of Chicago SD 299"

def extract_illinois_data_from_all_outcomes_data():
    """Extract the Illinois data from Opportunity Atlas outcomes data file"""
    # full CSV is too large to import into project
    data_source_path = Path("/mnt/c/Users/ahatc/Downloads/tract_outcomes_early.csv")
    data_destination_path = Path("data/illinois_tract_outcomes.csv")

    # Remove destination file if it already exists so data isn't duplicated
    data_destination_path.unlink(missing_ok=True)

    chunk_size = 50_000
    first_chunk = True

    for chunk in pd.read_csv(data_source_path, chunksize=chunk_size, dtype={"czname": str}):
        illinois_data = chunk[chunk["state"] == 17]

        illinois_data.to_csv(data_destination_path, mode="a", index=False, header=first_chunk)
        first_chunk = False

def extract_cook_county_data_from_covariates_data():
    """Extract the Cook County data from Opportunity Atlas tract covariates data"""
    covartiates_csv = Path("data/all_tract_covariates.csv")
    covariates_df = pd.read_csv(covartiates_csv)

    cook_county_data = covariates_df[(covariates_df.state == ILLINOIS) & (covariates_df.county == COOK_COUNTY)]

    cook_county_data.to_csv("data/cook_county_tract_covariates", index=False)

def extract_cps_data_from_crdc_data(file_name):
    """Extract CPS data from Civil Rights Data Collection data"""
    df = pd.read_csv(CRDC_DATA_DIR / file_name, low_memory=False)
    df = df[df["LEA_NAME"] == CPS]

    df.to_csv(CRDC_DATA_DIR / f"cps_{file_name}", index=False)


if __name__ == "__main__":
    extract_illinois_data_from_all_outcomes_data()
    extract_cook_county_data_from_covariates_data()

    crdc_file_names = [
        "corporal_punishment.csv",
        "expulsions.csv",
        "justice_facilities.csv",
        "offenses.csv",
        "referrals_and_arrests.csv",
        "restraints_and_seclusion.csv"
    ]
    for file in crdc_file_names:
        extract_cps_data_from_crdc_data(file)