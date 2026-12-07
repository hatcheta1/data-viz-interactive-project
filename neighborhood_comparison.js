import * as d3 from "https://cdn.jsdelivr.net/npm/d3@7/+esm";

const DATA_URL = "data/opportunity_atlas_outcomes_by_community_area.csv";

// neighborhood names in the data are all uppercase
const NAME_FIXES = { "Mckinley Park": "McKinley Park", "Ohare": "O'Hare" };
const cleanName = s => {
    const name = s.toLowerCase().replace(/\b[a-z]/g, c => c.toUpperCase());
    return NAME_FIXES[name] ?? name;
};

const W = 900, H = 520, R = 5, GAP = 2, COLS = 10, TOP = 80, BOTTOM = 50;
const STEP = 2 * R + GAP;
const N_DOTS = 100;
const PW = W / 2; // width of each neighborhood panel
const START_COLOR = "#999", YES_COLOR = "#002C8C", NO_COLOR = "#8B0000", NA_COLOR = "#ddd";
const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const DURATION_MS = 1200

const PANELS = [
    { key: "a", x: 0 },
    { key: "b", x: PW },
];

const STACKS = [
    { key: "yes", x: PW * 1 / 4, color: YES_COLOR },
    { key: "no",  x: PW * 3 / 4, color: NO_COLOR },
];

const OUTCOMES = [
    { key: "jail",      label: "Incarcerated (single-day snapshot)", yes: "Incarcerated",   no: "Not incarcerated" },
    { key: "married",   label: "Married",                            yes: "Married",        no: "Not married" },
    { key: "working",   label: "Working",                            yes: "Working",        no: "Not working" },
    { key: "kfr_top20", label: "Top 20% household income",           yes: "Top 20% income", no: "Below top 20%" },
];
const RACES = [
    {value: "pooled", label: "All races"},
    { value: "white", label: "White" },
    { value: "black", label: "Black" },
    { value: "hisp",  label: "Hispanic" },
];
const GENDERS = [
    { value: "pooled", label: "All genders" },
    { value: "male",   label: "Male" },
    { value: "female", label: "Female" },
];

const state = {
    a: "Hyde Park", b: "Englewood",
    outcome: "jail", race: "black", gender: "pooled",
    showing: 1,
};

function findNeighborhoodRow(data, neighborhood) {
    // one row per neighborhood; the rate is in the column for the chosen outcome, race and gender
    const area = data.find(d => d.community === neighborhood);
    const rate = area?.[`${state.outcome}_${state.race}_${state.gender}_mean`];
    if (rate == null) return undefined;
    // the estimates can fall below 0, so keep them in range
    const value = Math.max(0, Math.min(1, rate));
    return { value, dots_per_100: Math.round(value * 100) };
}

function buildDots(panel, row) {
    const dots = d3.range(N_DOTS).map(i => ({
    id: `${panel.key}-${i}`,
    i,
    group: row == null ? "na" : (i < row.dots_per_100 ? "yes" : "no"),
    // start: a 10 x 10 block near the top of the panel
    sx: panel.x + PW / 2 + ((i % COLS) - (COLS - 1) / 2) * STEP,
    sy: TOP + R + Math.floor(i / COLS) * STEP,
    }));

    for (const s of STACKS) {
        dots.filter(d => d.group === s.key)
            .reverse()
            .forEach((d, i) => {
            d.tx = panel.x + s.x + ((i % COLS) - (COLS - 1) / 2) * STEP;
            d.ty = H - BOTTOM - R - Math.floor(i / COLS) * STEP;
            d.tcolor = s.color;
            });
        }
        return dots;
}

const moved = d => state.showing && d.group !== "na";
const dotX = d => moved(d) ? d.tx : d.sx;
const dotY = d => moved(d) ? d.ty : d.sy;
const dotColor = d =>
d.group === "na" ? NA_COLOR : (moved(d) ? d.tcolor : START_COLOR);

// drawing
function draw(data) {
const svg = d3.select("#comparison_chart");
const outcome = OUTCOMES.find(o => o.key === state.outcome);

const panels = PANELS.map(p => ({ panel: p, neighborhood: state[p.key], row: findNeighborhoodRow(data, state[p.key]) }));
const dots = panels.flatMap(d => buildDots(d.panel, d.row));

// dot transition
const circles = svg.select("g.dots").selectAll("circle.dot")
    .data(dots, d => d.id)
    .join(enter => enter.append("circle")
        .attr("class", "dot")
        .attr("r", R)
        .attr("cx", dotX)
        .attr("cy", dotY)
        .attr("fill", dotColor));

circles.transition()
    .duration(REDUCED_MOTION ? 0 : DURATION_MS)
    .attr("cx", dotX)
    .attr("cy", dotY)
    .attr("fill", dotColor);

// neighborhood names
svg.selectAll("text.title").data(panels).join("text")
    .attr("class", "title")
    .attr("x", d => d.panel.x + PW / 2).attr("y", 26)
    .text(d => d.neighborhood);
svg.selectAll("text.subtitle").data(panels).join("text")
    .attr("class", "subtitle")
    .attr("x", d => d.panel.x + PW / 2).attr("y", 46)
    .text(d => d.row ? `${d3.format(".1%")(d.row.value)} ${outcome.yes.toLowerCase()}` : "");

// labels for dot stacks
const stackLabels = panels
    .filter(d => d.row)
    .flatMap(d => STACKS.map(s => ({
        x: d.panel.x + s.x,
        label: outcome[s.key],
        count: s.key === "yes" ? d.row.dots_per_100 : N_DOTS - d.row.dots_per_100,
    })));
svg.selectAll("text.label").data(stackLabels).join("text")
    .attr("class", "label")
    .attr("x", d => d.x).attr("y", H - 24)
    .attr("opacity", state.showing ? 1 : 0)
    .text(d => d.label);
svg.selectAll("text.count").data(stackLabels).join("text")
    .attr("class", "count")
    .attr("x", d => d.x).attr("y", H - 8)
    .attr("opacity", state.showing ? 1 : 0)
    .text(d => `${d.count} of ${N_DOTS}`);

// groups with too few children have no estimate
svg.selectAll("text.note").data(panels.filter(d => !d.row)).join("text")
    .attr("class", "note")
    .attr("x", d => d.panel.x + PW / 2).attr("y", TOP + 10 * STEP + 40)
    .text("No data: too few children in this group");
}

// page setup
d3.csv(DATA_URL, d3.autoType).then(data => {
    data.forEach(d => { d.community = cleanName(d.community); });
    const neighborhoods = [...new Set(data.map(d => d.community))].sort(d3.ascending);
    if (!neighborhoods.includes(state.a)) state.a = neighborhoods[0];
    if (!neighborhoods.includes(state.b)) state.b = neighborhoods[1] ?? neighborhoods[0];
    const neighborhoodOptions = neighborhoods.map(h => ({ value: h, label: h }));

    const container = d3.select("#neighborhood_comparison");
    const controls = container.append("div").attr("class", "controls");

    const CONTROLS = [
        { key: "a",       text: "Neighborhood A", options: neighborhoodOptions },
        { key: "b",       text: "Neighborhood B", options: neighborhoodOptions },
        { key: "outcome", text: "Outcome",        options: OUTCOMES.map(o => ({ value: o.key, label: o.label })) },
        { key: "race",    text: "Race",           options: RACES },
        { key: "gender",  text: "Gender",         options: GENDERS },
        ];

    for (const c of CONTROLS) {
        const label = controls.append("label").text(c.text);
        label.append("select")
        .attr("id", `select-${c.key}`)
        .on("change", e => {
            state[c.key] = c.key === "pctile" ? +e.target.value : e.target.value;
            draw(data);
        })
        .selectAll("option").data(c.options).join("option")
            .attr("value", d => d.value)
            .text(d => d.label);
        label.select("select").property("value", state[c.key]);
    }

    // Create a separate row for the button
    const buttonRow = container.append("div")
        .attr("class", "button-row");

    buttonRow.append("button")
        .attr("id", "comparison_toggle")
        .text(state.showing ? "Reset" : "Show outcomes")
        .on("click", () => {
            state.showing = !state.showing;
            d3.select("#comparison_toggle")
                .text(state.showing ? "Reset" : "Show outcomes");
            draw(data);
        });

    const svg = container.append("svg")
        .attr("id", "comparison_chart")
        .attr("width", W)
        .attr("height", H)
        .attr("viewBox", `0 0 ${W} ${H}`);

    svg.append("line")
        .attr("class", "divider")
        .attr("x1", W / 2)
        .attr("x2", W / 2)
        .attr("y1", 10)
        .attr("y2", H - 10);

    svg.append("g").attr("class", "dots");
    draw(data);
});