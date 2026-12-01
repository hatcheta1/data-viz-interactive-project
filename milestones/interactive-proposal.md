# Ashanti Hatchett

## Description

I plan to compare outcomes for children that grew up in different Chicago neighborhoods, to display how neighborhood characteristics might contribute to future outcomes. I am particularly intrested in comparing neighborhood school characteristics to outcomes.

## Technical Plan re: Option A/B/C/D

I plan on doing Option A, a large interactive using `D3.js`. I'd like to create a simulation that illustrates the outcomes of children in different Chicago neighborhoods, with the ability to compare selected neighborhodos. For example, the visualization begins with 100 children from each neighborhood, represented by 100 dots, and those dots move to paths of different outcomes (jail, married, adult income level, etc.). The neighborhoods and outcome(s) could be selected in a dropdown menu.

Aggregated data about schools in the selected neighborhoods could be displayed in a sidebar to directly compare future outcomes to school characteristics.

Inspiration:
* [Income Mobility Charts for Girls, Asian-Americans and Other Groups. Or Make Your Own.](https://www.nytimes.com/interactive/2018/03/27/upshot/make-your-own-mobility-animation.html)
* [A Day in the Life of Americans](https://flowingdata.com/2015/12/15/a-day-in-the-life-of-americans/)

Alternatively, I could display the outcomes on a map of Chicago. However, the original data is already displayed that way [here](https://www.opportunityatlas.org/).

## Mockup

![Hand-drawn interactive project mockup](../images/proposal_mockup.jpeg)

## Data Sources

### Data Source 1: Opportunity Atlas Neighborhood Mobility Outcomes

URL: https://cdn.www.census.gov/programs-surveys/ces/data/public-use-data/opportunity-atlas-data-tables.html

The Opportunity Atlas Neighborhood Mobility Outcomes data houses outcomes at age 35 for 20 million individuals on the neighborhood level, mapped by where they grew up as children. However, I will be focusing on Chicago. So, the data will have much fewer rows after cleaning.

#### All Outcomes by Census Tract, Race, Gender and Parental Income Percentile

Size: 73279 rows, ~7000 columns

This data is about children born 1978-1983, and provides percentages for outcomes such as jail, household income, teen birth, etc. Much of the outcomes data is from 2014-15.

#### Neighborhood Characteristics by Census Tract

Size: 74124 rows, 35 columns

This data includes data about census tracts from the 2010 Census. Some of the variables include annual job growth, employment rate, foreign born residents, mean household income, etc.

### Data Source 2: Illinois State Board of Education Report Card

URL: https://www.isbe.net/pages/illinois-state-report-card-data.aspx

Size: 4649 rows, 899 columns

This data has information about student performance at each school and school district in Illinois.

### Data Source 3: Civil Rights Data Collection (CRDC)

URL: https://civilrightsdata.ed.gov/data 

CRDC has data about student discipline, restraint and seclusion, and referral to law enforcement -- this data is split across topic and year, so there a few different datasets that could be merged to gain a better picture of the a school's punitive measures.

## Questions

1. I am interested in incorporating CPS data at the nighborhood-level to compare school quality vs. adult outcomes (particularly the use of punishment at schools vs. percentage of those children who ). However, I worry that this may be misleading since the data will have a time disconnect. The Opportunity Insights data includes people born 1978-1992, but I would want school data to be more recent so that it is more relevant today's audience -- therefore the data about schools today may not reflect the schools at the time that they were being attended by those whose outcomes are being displayed in the visualization. Would it still be okay to include this data, as long as there's a disclaimer on the page?

2. I am worried that the Oppotunity Insights data is a bit too old, considering the bulk of it is from the 2010s (from people borm 1978-1983). There is, however, data that is more recent (from people born 1992), but the only outcomes that it measures are income and employment -- and I'm particularly interested in the jail outcome, so I'd prefer to use data that includes that. Do you think that outcomes in the 2010s will be too far back to be relevant today?