import * as d3 from "https://cdn.jsdelivr.net/npm/d3@7/+esm";

const DATA_URL = "data/opportunity_atlas_outcomes_by_community_area.csv";

const OUTCOME = "jail", GENDER = "pooled";

// TODO: access actual numbers from outcomes data
const NUM_KIDS = 500;

const W = 900, H = 600, TOP = 110, BOTTOM = 50;
// dimensions for each race cluster
const CLUSTER_W = 270, CLUSTER_H = 250;
// dimensions for incarcerated cluster
const PILE_X = W / 2, PILE_W = 420, PILE_H = 110;
// distance between dots
const SPACING = 2.3;
// dot size range
const MAX_R = 6, MIN_R = 0.8;

const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const DURATION_MS = 800;

// one cluster per race at the top of the page
const RACES = [
    { key: "white", label: "White",    x: W * 1 / 6, color: "#1b9e77" },
    { key: "black", label: "Black",    x: W * 3 / 6, color: "#d95f02" },
    { key: "hisp",  label: "Hispanic", x: W * 5 / 6, color: "#7570b3" },
];

const state = { neighborhood: "Rogers Park", showing: false };

const NAME_FIXES = { "Mckinley Park": "McKinley Park", "Ohare": "O'Hare" };
const cleanName = s => {
    const name = s.toLowerCase().replace(/\b[a-z]/g, c => c.toUpperCase());
    return NAME_FIXES[name] ?? name;
};

function groupsFor(data, neighborhood) {
    // one row per neighborhood, with a column for every outcome/race/gender combination
    const area = data.find(d => d.community === neighborhood);
    const all = RACES.map(race => {
        const rate = area?.[`${OUTCOME}_${race.key}_${GENDER}_mean`];
        const kids = area?.[`kid_${race.key}_${GENDER}_n`];
        return {
            race,
            // the estimates can fall below 0, so keep them in range
            row: rate == null ? undefined : {
                value: Math.max(0, Math.min(1, rate)),
                n_kids: kids ?? NUM_KIDS,
                placeholder: kids == null,
            },
        };
    });
    const present = all.filter(g => g.row);
    present.forEach(g => {
        g.n = g.row.n_kids;
        g.yes = Math.round(g.n * g.row.value);
    });
    return { all, present };
}

function buildGrid(n, w, h, step) {
    const maxCols = Math.max(1, Math.floor(w / step));
    let cols = Math.min(maxCols, Math.max(1, Math.ceil(Math.sqrt(n * w / h))));
    let rows = Math.ceil(n / cols);
    if (rows * step > h) {
        cols = maxCols;
        rows = Math.ceil(n / cols);
    }
    return { cols, rows, fits: rows * step <= h };
    }

function chooseRadius(present, nYes) {
    /// choose dot radius to fit within cluster dimensions
    for (let r = MAX_R; r > MIN_R; r -= 0.1) {
        const step = SPACING * r;
        if (present.every(g => buildGrid(g.n, CLUSTER_W, CLUSTER_H, step).fits)
            && buildGrid(nYes, PILE_W, PILE_H, step).fits) return r;
    }
    return MIN_R;
}

function buildDots(present, r) {
    const step = SPACING * r;
    const dots = [];
    for (const g of present) {
        /* The incarcerated children are the last ones in the cluster, 
        so they leave from the bottom edge. */
        const { cols } = buildGrid(g.n, CLUSTER_W, CLUSTER_H, step);
        d3.range(g.n).forEach(j => dots.push({
        id: `${g.race.key}-${j}`,
        race: g.race,
        group: j >= g.n - g.yes ? "yes" : "no",
        sx: g.race.x + ((j % cols) - (cols - 1) / 2) * step,
        sy: TOP + r + Math.floor(j / cols) * step,
        }));
    }

    const yesDots = dots.filter(d => d.group === "yes");
    const { cols } = buildGrid(yesDots.length, PILE_W, PILE_H, step);
    yesDots.forEach((d, i) => {
        d.tx = PILE_X + ((i % cols) - (cols - 1) / 2) * step;
        d.ty = H - BOTTOM - r - Math.floor(i / cols) * step;
    });
    return dots;
}

// only incarcerated dots leave their cluster
const dotX = d => (state.showing && d.group === "yes") ? d.tx : d.sx;
const dotY = d => (state.showing && d.group === "yes") ? d.ty : d.sy;


function draw(data) {
    const svg = d3.select("#single_chart");
    const { all, present } = groupsFor(data, state.neighborhood);
    const nYes = d3.sum(present, g => g.yes);
    const total = d3.sum(present, g => g.n);
    const r = chooseRadius(present, nYes);
    const dots = buildDots(present, r);

    const circles = svg.select("g.dots").selectAll("circle.dot")
        .data(dots, d => d.id)
        .join(enter => enter.append("circle")
        .attr("class", "dot")
        .attr("cx", dotX)
        .attr("cy", dotY));
    circles
        .attr("r", r)
        .attr("fill", d => d.race.color);

    circles
        .filter(function (d) {
        return +this.getAttribute("cx") !== dotX(d) || +this.getAttribute("cy") !== dotY(d);
        })
        .transition()
        .duration(REDUCED_MOTION ? 0 : DURATION_MS)
        .attr("cx", dotX)
        .attr("cy", dotY);

    // neighborhood labels
    svg.selectAll("text.title").data([state.neighborhood]).join("text")
        .attr("class", "title")
        .attr("x", W / 2).attr("y", 26)
        .text(d => d);
    // svg.selectAll("text.subtitle").data([total]).join("text")
    //     .attr("class", "subtitle")
    //     .attr("x", W / 2).attr("y", 46)
    //     .text(d => d ? `${d3.format(",")(d)} children in the data` : "No data for this neighborhood");

    // race labels and incarceration rate
    svg.selectAll("text.group-label").data(present, g => g.race.key).join("text")
        .attr("class", "group-label")
        .attr("x", g => g.race.x).attr("y", TOP - 26)
        .text(g => g.race.label);
    svg.selectAll("text.group-count").data(present, g => g.race.key).join("text")
        .attr("class", "group-count")
        .attr("x", g => g.race.x).attr("y", TOP - 10)
        .text(g => state.showing
        ? `${d3.format(".1%")(g.row.value)} incarcerated`
        : `${d3.format(",")(g.n)} children`);

    // incarcerated group label
    const pile = present.length ? [{ label: "Incarcerated" }] : [];
    svg.selectAll("text.label").data(pile).join("text")
        .attr("class", "label")
        .attr("x", PILE_X).attr("y", H - 24)
        .text(d => d.label);
    svg.selectAll("text.count").data(pile).join("text")
        .attr("class", "count")
        .attr("x", PILE_X).attr("y", H - 8)
        .attr("opacity", state.showing ? 1 : 0)
        .text(() => `${d3.format(",")(nYes)} of ${d3.format(",")(total)} children (${d3.format(".1%")(nYes / total)})`);

    // groups with too few children have no estimate
    const missing = all.filter(g => !g.row).map(g => g.race.label);
    d3.select("#missing").text(
        present.length && missing.length
        ? `Not shown (too few children in the data): ${missing.join(", ")}.`
        : "");
}

// page setup
d3.csv(DATA_URL, d3.autoType).then(data => {
    data.forEach(d => { d.community = cleanName(d.community); });
    const neighborhoods = [...new Set(data.map(d => d.community))].sort(d3.ascending);
    if (!neighborhoods.includes(state.neighborhood)) state.neighborhood = neighborhoods[0];

    const container = d3.select("#single_neighborhood");
    const controls = container.append("div").attr("class", "controls");

    const label = controls.append("label").text("Neighborhood");
    label.append("select")
        .attr("id", "select-neighborhood")
        .on("change", e => {
            state.neighborhood = e.target.value;
            state.showing = false;
            d3.select("#single_toggle").text("Show outcomes");
            draw(data);
        })
        .selectAll("option").data(neighborhoods).join("option")
        .attr("value", d => d)
        .text(d => d);
    label.select("select").property("value", state.neighborhood);

    controls.append("button")
        .attr("id", "single_toggle")
        .text("Show outcomes")
        .on("click", () => {
            state.showing = !state.showing;
            d3.select("#single_toggle").text(state.showing ? "Reset" : "Show outcomes");
            draw(data);
        });

    const svg = container.append("svg")
        .attr("id", "single_chart")
        .attr("width", W).attr("height", H)
        .attr("viewBox", `0 0 ${W} ${H}`);
    svg.append("g").attr("class", "dots");

    draw(data);
});
