# Visualizing the School-to-Prison Pipeline in Chicago

Ashanti Hatchett

## Description

In this project, you can compare the outcomes of people who grow up in the 77 Chicago community areas. Then, you can see the racial breakdown of the incarceration outcome for a community area, and compare that to various statistics about the use of discipline at schools in that community area.

The goal of this project is to see how the use of discipline at schools in a neighborhood might contribute to the prevalence of incarceration for those who grew up in that neighborhood. Another goal is to compare the "carcerality", or use of discipline, of schools in different Chicago community areas.

[You can view the live project here.](https://hatcheta1.github.io/data-viz-interactive-project/)

![Screenshot of webpage, including a visualization that compares rates of incaceration in Hyde Park and Woodlawn](images/final_screenshot.png)

## Data Sources

#### Outcomes Data

The data for outcomes comes from [Opportunity Atlas](https://cdn.www.census.gov/programs-surveys/ces/data/public-use-data/opportunity-atlas-data-tables.html). It is the data table titled "All Outcomes by Census Tract Race, Gender and Parental Income Percentile". This data was then aggregated to the Chicago community area level, using the following data from the Chicago Data Portal: [2010 Census Tract Boundaries](https://data.cityofchicago.org/Facilities-Geographic-Boundaries/Boundaries-Census-Tracts-2010-Map/5jrd-6zik) (since the Opportunity Atlas data is from the 2010s) and [Community Areas Boundaries](https://data.cityofchicago.org/Facilities-Geographic-Boundaries/Boundaries-Community-Areas-Map/cauq-8yn6). The aggregation script is inspired by a similar process done by the City of Chicago to aggregate Census tract-level data to the ward level, [which can be found here](https://github.com/Chicago/5-Year-ACS-Survey-Data/tree/main).

All of this raw data is quite large (Opportunity Atlas data includes every Census tract in the US; boundaries data is in GeoJSON), so it is not included in the repository. However, the Opportunity Atlas data aggregated to the community area level can be found in the repository (`data/opportunity_atlas_outcomes_by_community_area.csv`), and the raw data can be downloaded at the above link.

#### School Data

##### [Chicago Public Schools School Progress Report](https://data.cityofchicago.org/Education/Chicago-Public-Schools-School-Progress-Reports-SY2/twrw-chuq/about_data)

This data is based on 2023-2024 data. It was used for school locations (used to find community-area mean and median valaues), and variables about attendance and graduation rates, etc. The raw data can be found at the above link, the data included in the repository is aggregated to the community area level (`data/school_output/summary_by_community_area.csv`) and the city-wide level (`data/school_output/summary_overall.csv`).

##### [Civil Rights Data Collection](https://civilrightsdata.ed.gov/data)

The data used here is from 2023-2024, and was used for information about schools' disciplinary rates. The raw data can be found at the above link, the data included in this repository is aggregated to the community area level (`data/school_output/summary_by_community_area.csv`) and the city-wide level (`data/school_output/summary_overall.csv`), combined with the CPS Progress Report data.

If you download the raw data, use the link in the column titles "Downloadable Data Files", which will download a zipfile to your device called `2023-24-crdc-data`. You will find the needed data in the `SCH` folder. The following files are included in the aggregated data in this repository:
* Corporal Punishment
* Expulsions
* Justice Facilities
* Offenses
* Referrals and Arrests
* Restraints and Seclusion
* Suspensions
All files were renamed using snake case (ex. Corporal Punishment -> corporal_pubishment.csv) and placed in the `data/crdc` folder.

## Running the Project Locally

### Install Dependencies
Install dependencies with `uv sync`.

### Prepare data
Once all raw data is downloaded using the links from the [Data Sources](#data-sources) section, you can run the scripts to clean and aggregate the data.

1. Extract Chicago and Illinois data from the Opportunity Atlas and Civil Rights Data Collection data.

```bash
uv run python data_cleaning_and_aggregation/extract_chicago_data.py
```

2. Aggregate Opportunity Atlas data to the community area level

```bash
uv run python data_cleaning_and_aggregation/aggregate_census_tract_data.py
```

3. Merge Chicago Public Schools Progress Report and Civil Rights Data Collection data

```bash
uv run python data_cleaning_and_aggregation/merge_chicago_school_data.py
```

4. Calculate the Disciplinary Index for each school and community area

```bash
uv run python data_cleaning_and_aggregation/carceral_index.py
```
### Local preview
Run a local preview of the webpage with `uvx livereload` or `python -m http.server`.