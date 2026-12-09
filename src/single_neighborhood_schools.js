import * as d3 from "https://cdn.jsdelivr.net/npm/d3@7/+esm";

// Outputs of merge_cps_crdc.py (copy them into your data/ folder)
const AREA_URL = "data/school_output/summary_by_community_area.csv";
const CITY_URL = "data/school_output/summary_overall.csv";
const CARCERAL_INDEX_URL = "data/carceral_index/carceral_index_community_areas.csv"

const W = 900;
const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const DURATION_MS = 600;

// ---- bar panel layout -------------------------------------------------------
const TOP = 78;                 // room for title + legend
const LABEL_X = 8;
const BAR_X = 260, BAR_W = 390;
const AREA_COL_X = 672, CITY_COL_X = 770;
const PANEL_H = 34, PANEL_GAP = 14, ROW_H = 36, BAR_H = 14;

// ---- scatter layout ---------------------------------------------------------
const SC = { H: 520, t: 24, r: 36, b: 62, l: 74 };

const COLORS = { area: "#8B0000", others: "#999" };

const NAME_FIXES = { "Mckinley Park": "McKinley Park", "Ohare": "O'Hare" };
const cleanName = s => {
    const name = String(s).toLowerCase().replace(/\b[a-z]/g, c => c.toUpperCase());
    return NAME_FIXES[name] ?? name;
};

const isNum = v => typeof v === "number" && Number.isFinite(v);
const dec = d3.format(".1f");
const pct = v => `${dec(v)}%`;
const days = v => `${dec(v)} days`;

// Every metric is a column prefix in the summary CSVs: <key>_mean, <key>_median, <key>_count.
// `domain` pins the bar scale (percent metrics); otherwise it's fitted to the data.
const PANELS = [
    { title: "Attendance and truancy", note: "% of students", metrics: [
        { key: "Chronic_Truancy_Pct", label: "Chronically truant students", fmt: pct, domain: [0, 100] },
        { key: "Student_Attendance_Year_2_Pct", label: "Attendance rate", fmt: pct, domain: [0, 100] },
    ] },
    { title: "Graduation and college", note: "% of students (high schools only)", metrics: [
        { key: "Freshmen_On_Track_School_Pct_Year_2", label: "Freshmen on track", fmt: pct, domain: [0, 100] },
        { key: "Graduation_4_Year_School_Pct_Year_2", label: "4-year graduation rate", fmt: pct, domain: [0, 100] },
        { key: "One_Year_Dropout_Rate_Year_2_Pct", label: "One-year dropout rate", fmt: pct, domain: [0, 100] },
        { key: "College_Enrollment_School_Pct_Year_2", label: "College enrollment", fmt: pct, domain: [0, 100] },
        { key: "College_Persistence_School_Pct_Year_2", label: "College persistence", fmt: pct, domain: [0, 100] },
    ] },
    { title: "Suspensions and expulsions", note: "per school unless noted", metrics: [
        { key: "Suspensions_Per_100_Students_Year_2_Pct", label: "Suspensions per 100 students", fmt: dec },
        { key: "Misconducts_To_Suspensions_Year_2_Pct", label: "Misconducts ending in suspension", fmt: pct, domain: [0, 100] },
        { key: "Average_Length_Suspension_Year_2_Pct", label: "Average suspension length", fmt: days },
        { key: "expulsions", label: "Students expelled", fmt: dec },
    ] },
    { title: "Police involvement", note: "students per school unless noted", metrics: [
        { key: "referrals_to_law_enforcement", label: "Referrals to law enforcement", fmt: dec },
        { key: "referrals_to_law_enforcement_pct_black", label: "Black share of referrals", fmt: pct, domain: [0, 100] },
        { key: "school_arrests", label: "School-related arrests", fmt: dec },
        { key: "school_arrests_pct_black", label: "Black share of arrests", fmt: pct, domain: [0, 100] },
    ] },
    { title: "Restraint and seclusion", note: "incidents per school", metrics: [
        { key: "physical_restraint_instances", label: "Physical restraint incidents", fmt: dec },
        { key: "seclusion_instances", label: "Seclusion incidents", fmt: dec },
        { key: "restraint_seclusion_instances_total", label: "All restraint + seclusion", fmt: dec },
    ] },
];

const STATS = [{ key: "mean", label: "Mean" }, { key: "median", label: "Median" }];

const state = { neighborhood: "Woodlawn", stat: "mean", x: null, y: null };

// ---- helpers ----------------------------------------------------------------
const valueOf = (row, key, stat) => {
    const v = row?.[`${key}_${stat}`];
    return isNum(v) ? v : null;
};

function waitFor(selector, ms) {
    // the jail chart builds its <select> asynchronously, so poll for it briefly
    return new Promise(resolve => {
        const t0 = performance.now();
        (function check() {
            const el = document.querySelector(selector);
            if (el || performance.now() - t0 > ms) return resolve(el);
            setTimeout(check, 100);
        })();
    });
}

function buildLayout(areaCols, cityMap) {
    // keep only metrics that exist in both summary files (constant columns were dropped upstream)
    let y = TOP;
    const panels = [], rows = [];
    for (const p of PANELS) {
        const ms = p.metrics.filter(m => areaCols.has(`${m.key}_mean`) && cityMap.has(m.key));
        if (!ms.length) continue;
        panels.push({ title: p.title, note: p.note, y });
        y += PANEL_H;
        ms.forEach(m => { rows.push({ ...m, y }); y += ROW_H; });
        y += PANEL_GAP;
    }
    return { panels, rows, height: y + 6 };
}

function rowDomain(row, areas, stat, areaVal, cityVal) {
    if (row.domain) return row.domain;
    const vals = areas.map(a => valueOf(a, row.key, stat)).filter(v => v !== null).sort(d3.ascending);
    // 95th percentile keeps one outlier community area from flattening every other bar
    const top = Math.max(d3.quantile(vals, 0.95) ?? 0, areaVal ?? 0, cityVal ?? 0);
    return [0, top > 0 ? top * 1.1 : 1];
}

// ---- page setup -------------------------------------------------------------
Promise.all([d3.csv(AREA_URL, d3.autoType), d3.csv(CITY_URL, d3.autoType), d3.csv(CARCERAL_INDEX_URL, d3.autoType)]).then(async ([areas, cityRows, carceralRows]) => {
    areas.forEach(d => { d.community = cleanName(d.community_area); });
    const areaByName = new Map(areas.map(d => [d.community, d]));
    const cityMap = new Map(cityRows.map(d => [d.metric, d]));

    carceralRows.forEach(d => {
        d.community = cleanName(d.community_area);
    });
    const carceralByName = new Map(
        carceralRows.map(d => [d.community, d])
    )
    const areaCols = new Set(areas.columns);
    const layout = buildLayout(areaCols, cityMap);
    const metricList = layout.rows;   // metrics available for the scatterplot too
    const metricByKey = new Map(metricList.map(m => [m.key, m]));
    if (!metricList.length) { console.warn("No school metrics found in", AREA_URL); return; }

    state.x = metricByKey.has("Chronic_Truancy_Pct") ? "Chronic_Truancy_Pct" : metricList[0].key;
    state.y = metricByKey.has("Suspensions_Per_100_Students_Year_2_Pct")
        ? "Suspensions_Per_100_Students_Year_2_Pct" : metricList[Math.min(1, metricList.length - 1)].key;

    // container goes right after the jail-outcomes chart if the page doesn't already have one
    let container = d3.select("#single_schools");
    if (container.empty()) {
        container = d3.create("div").attr("id", "single_schools");
        const prev = document.querySelector("#single_neighborhood");
        if (prev) prev.after(container.node()); else document.body.append(container.node());
    }

    // follow the neighborhood chosen in the jail chart; fall back to our own selector
    const shared = await waitFor("#select-neighborhood", 4000);
    const controls = container.append("div").attr("class", "controls");
    const neighborhoods = [...new Set(areas.map(d => d.community))].sort(d3.ascending);

    if (shared) {
        state.neighborhood = shared.value;
        shared.addEventListener("change", () => { state.neighborhood = shared.value; drawAll(); });
    } else {
        if (!neighborhoods.includes(state.neighborhood)) state.neighborhood = neighborhoods[0];
        const l = controls.append("label").text("Neighborhood ");
        l.append("select").attr("id", "select-school-neighborhood")
            .on("change", e => { state.neighborhood = e.target.value; drawAll(); })
            .selectAll("option").data(neighborhoods).join("option")
            .attr("value", d => d).text(d => d);
        l.select("select").property("value", state.neighborhood);
    }

    function setNeighborhood(name) {
        // clicking a scatterplot dot updates the jail chart too, when it is on the page
        const inShared = shared && [...shared.options].some(o => o.value === name);
        if (inShared) {
            shared.value = name;
            shared.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
            // not in the jail chart's list (or no jail chart on the page): update only this section
            state.neighborhood = name;
            d3.select("#select-school-neighborhood").property("value", name);
            drawAll();
        }
    }

    const statLabel = controls.append("label").text("Compare using ");
    statLabel.append("select").attr("id", "select-school-stat")
        .on("change", e => { state.stat = e.target.value; drawAll(); })
        .selectAll("option").data(STATS).join("option")
        .attr("value", d => d.key).text(d => d.label);

    // ---- carceral index visualization -------------------------------------------

    container.append("h3")
        .attr("class", "carceral-title")
        .text("Carceral Index")

    container.append("p")
        .attr("class", "carceral-subtitle")
        .text("Carceral index across schools in this community area");

    // Explanatory note
    container.append("p")
        .attr("id", "carceral_note")
        .attr("class", "note")
        .text(
            "The disciplinary index indicates how schools in this community area " +
            "compare with schools across Chicago. A value of X means that " +
            "the neighborhood's schools have, on average, a higher disciplinary index than " +
            "approximately X% of schools in Chicago."
        );

    const carceralSvg = container.append("svg")
        .attr("id", "carceral_index")
        .attr("role", "img")
        .attr("aria-label", "Carceral index for the selected community area")
        .attr("width", W)
        .attr("height", 145)
        .attr("viewBox", `0 0 ${W} 145`);

    // Scale from 0 to 100
    const carceralScale = d3.scaleLinear()
        .domain([0, 100])
        .range([0, W - 40])
        .clamp(true);

    // Neighborhood name
    carceralSvg.append("text")
        .attr("class", "carceral-neighborhood")
        .attr("x", 20)
        .attr("y", 25)
        .attr("font-size", 13)
        .attr("fill", "currentColor");

    // Index value
    carceralSvg.append("text")
        .attr("class", "carceral-value")
        .attr("x", 20)
        .attr("y", 65)
        .attr("font-size", 30)
        .attr("font-weight", 700)
        .attr("fill", "#8B0000");

    // Background track
    carceralSvg.append("rect")
        .attr("class", "carceral-track")
        .attr("x", 20)
        .attr("y", 82)
        .attr("width", W - 40)
        .attr("height", 14)
        .attr("rx", 3)
        .attr("fill", "currentColor")
        .attr("opacity", 0.12);

    // Filled rectangle
    carceralSvg.append("rect")
        .attr("class", "carceral-bar")
        .attr("x", 20)
        .attr("y", 82)
        .attr("width", 0)
        .attr("height", 14)
        .attr("rx", 3)
        .attr("fill", "#8B0000");

    // Scale labels
    [0, 50, 100].forEach(tick => {
        carceralSvg.append("text")
            .attr("x", 20 + carceralScale(tick))
            .attr("y", 116)
            .attr("text-anchor", "middle")
            .attr("font-size", 11)
            .attr("fill", "currentColor")
            .attr("opacity", 0.7)
            .text(tick);
    });

    

    // bar panels
    const barSvg = container.append("svg")
        .attr("id", "school_bars").attr("role", "img")
        .attr("aria-label", "School indicators for this community area compared with Chicago-wide values")
        .attr("width", W).attr("height", layout.height)
        .attr("viewBox", `0 0 ${W} ${layout.height}`);
    barSvg.append("g").attr("class", "panels");
    barSvg.append("g").attr("class", "rows");

    // scatterplot
    container.append("h2").attr("class", "school-scatter-title").text("How community areas compare in school characteristics");
    container.append("p")
        .attr("id", "scatter_note")
        .text(
            "Use the drop-down menus to choose the variables that you " +
            "want to compare across community areas. Dot size correlates " +
            "to the number of schools from a community area that appear in the data: " +
            "community areas with more schools have a larger dot."
        );
    const scControls = container.append("div").attr("class", "controls");
    const axisSelect = (labelText, id, which) => {
        const l = scControls.append("label").text(labelText);
        l.append("select").attr("id", id)
            .on("change", e => { state[which] = e.target.value; drawScatter(); })
            .selectAll("option").data(metricList).join("option")
            .attr("value", d => d.key).text(d => d.label);
        l.select("select").property("value", state[which]);
    };
    axisSelect("X axis ", "select-school-x", "x");
    axisSelect("Y axis ", "select-school-y", "y");

    const scSvg = container.append("svg")
        .attr("id", "school_scatter").attr("role", "img")
        .attr("aria-label", "Scatterplot of school indicators across Chicago community areas")
        .attr("width", W).attr("height", SC.H)
        .attr("viewBox", `0 0 ${W} ${SC.H}`);
    scSvg.append("g").attr("class", "axis-x");
    scSvg.append("g").attr("class", "axis-y");
    scSvg.append("g").attr("class", "refs");
    scSvg.append("g").attr("class", "points");
    scSvg.append("g").attr("class", "point-labels");

    container.append("p").attr("id", "school_note").attr("class", "note").text(
        "Each value summarizes the schools in the community area (CPS progress reports and 2023-24 CRDC data, " +
        "linked by school name, so a few schools may be missing). Chicago-wide values use all schools in the data. " +
        "Counts are students or incidents per school; graduation measures cover high schools only.");

    const dur = () => (REDUCED_MOTION ? 0 : DURATION_MS);

    // ---- draw carceral index ----------------------------------------------------
    function drawCarceralIndex() {

        const area = carceralByName.get(state.neighborhood);

        const value = area ? +area.carceral_index_100 : NaN;

        // Handle missing data
        if (!Number.isFinite(value)) {
            carceralSvg.select(".carceral-neighborhood")
                .text(state.neighborhood);

            carceralSvg.select(".carceral-value")
                .text("No data");

            carceralSvg.select(".carceral-bar")
                .transition()
                .duration(dur())
                .attr("width", 0);

            container.select("#carceral_note")
                .text("Carceral index data is not available for this community area.");

            return;
        }

        // Update neighborhood name
        carceralSvg.select(".carceral-neighborhood")
            .text(state.neighborhood);

        // Update index value
        carceralSvg.select(".carceral-value")
            .text(value.toFixed(2));

        // Animate the rectangle to match the index
        carceralSvg.select(".carceral-bar")
            .transition()
            .duration(dur())
            .attr("width", carceralScale(value));

        // Update explanatory note
        container.select("#carceral_note")
            .text(
                `A disciplinary index of ${value.toFixed(2)} means that schools in ` +
                `${state.neighborhood} have a higher disciplinary index than ` +
                `approximately ${value.toFixed(2)}% of schools in Chicago.`
            );
    }

    // ---- bar panels -----------------------------------------------------------
    function drawBars() {
        const area = areaByName.get(state.neighborhood);
        const stat = state.stat;
        const statName = STATS.find(s => s.key === stat).label.toLowerCase();

        const rows = layout.rows.map(r => {
            const value = valueOf(area, r.key, stat);
            const cv = cityMap.get(r.key)?.[stat];
            const city = isNum(cv) ? cv : null;
            const n = area?.[`${r.key}_count`];
            const domain = rowDomain(r, areas, stat, value, city);
            return { ...r, value, city, n: isNum(n) ? n : 0,
                scale: d3.scaleLinear().domain(domain).range([0, BAR_W]).clamp(true) };
        });

        // title, subtitle and legend
        barSvg.selectAll("text.title").data([state.neighborhood]).join("text")
            .attr("class", "title").attr("x", W / 2).attr("y", 24)
            .style("text-anchor", "middle").attr("font-size", 24).attr("font-weight", 600)
            .attr("fill", "currentColor").text(d => `Characteristics of Schools in ${d}`)
        barSvg.selectAll("text.subtitle").data([area?.n_schools ?? 0]).join("text")
            .attr("class", "subtitle").attr("x", W / 2).attr("y", 44)
            .style("text-anchor", "middle").attr("font-size", 13).attr("fill", "currentColor").attr("opacity", 0.75)
            .text(d => d ? `${d3.format(",")(d)} schools in the data · bars show the ${statName} across them`
                         : "No school data for this neighborhood");

        const legend = [
            { id: "area-head", x: AREA_COL_X, text: "This area", anchor: "start" },
            { id: "city-head", x: CITY_COL_X, text: "Chicago", anchor: "start" },
        ];
        barSvg.selectAll("text.col-head").data(legend, d => d.id).join("text")
            .attr("class", "col-head").attr("x", d => d.x).attr("y", TOP - 8)
            .style("text-anchor", d => d.anchor).attr("font-size", 11).attr("font-weight", 600)
            .attr("fill", "currentColor").text(d => d.text);
        const swatches = [
            { id: "bar", kind: "bar", x: BAR_X, label: "This community area" },
            { id: "line", kind: "line", x: BAR_X + 170, label: `Chicago-wide ${statName}` },
        ];
        const sw = barSvg.selectAll("g.swatch").data(swatches, d => d.id).join(enter => {
            const g = enter.append("g").attr("class", "swatch");
            g.append("rect").attr("width", 18).attr("height", 10).attr("y", -10).attr("rx", 2);
            g.append("line").attr("y1", -13).attr("y2", 3).attr("stroke", "currentColor").attr("stroke-width", 2.5);
            g.append("text").attr("x", 24).attr("y", -1).attr("font-size", 11).attr("fill", "currentColor");
            return g;
        }).attr("transform", d => `translate(${d.x},${TOP - 8})`);
        sw.select("rect").attr("fill", COLORS.area).attr("display", d => (d.kind === "bar" ? null : "none"));
        sw.select("line").attr("x1", 9).attr("x2", 9).attr("display", d => (d.kind === "line" ? null : "none"));
        sw.select("text").text(d => d.label);

        // panel headers
        barSvg.select("g.panels").selectAll("g.panel").data(layout.panels, d => d.title).join(enter => {
            const g = enter.append("g").attr("class", "panel").attr("transform", d => `translate(0,${d.y})`);
            g.append("text").attr("class", "panel-title").attr("x", LABEL_X).attr("y", 22)
                .attr("font-size", 14).attr("font-weight", 600).attr("fill", "currentColor")
                .text(d => d.title);
            g.append("text").attr("class", "panel-note").attr("x", BAR_X).attr("y", 22)
                .attr("font-size", 11).attr("fill", "currentColor").attr("opacity", 0.65).text(d => d.note);
            g.append("line").attr("x1", LABEL_X).attr("x2", W - 8).attr("y1", 28).attr("y2", 28)
                .attr("stroke", "currentColor").attr("opacity", 0.2);
            return g;
        });

        // one row per metric
        const rowSel = barSvg.select("g.rows").selectAll("g.row").data(rows, d => d.key).join(enter => {
            const g = enter.append("g").attr("class", "row").attr("transform", d => `translate(0,${d.y})`);
            g.append("text").attr("class", "row-label").attr("x", LABEL_X).attr("y", ROW_H / 2 - 2)
                .attr("font-size", 13).attr("fill", "currentColor");
            g.append("text").attr("class", "row-n").attr("x", LABEL_X).attr("y", ROW_H / 2 + 11)
                .attr("font-size", 10).attr("fill", "currentColor").attr("opacity", 0.6);
            g.append("rect").attr("class", "track").attr("x", BAR_X).attr("y", (ROW_H - BAR_H) / 2)
                .attr("width", BAR_W).attr("height", BAR_H).attr("rx", 2)
                .attr("fill", "currentColor").attr("opacity", 0.08);
            g.append("rect").attr("class", "bar").attr("x", BAR_X).attr("y", (ROW_H - BAR_H) / 2)
                .attr("width", 0).attr("height", BAR_H).attr("rx", 2).attr("fill", COLORS.area);
            g.append("line").attr("class", "city-line").attr("y1", 3).attr("y2", ROW_H - 3)
                .attr("stroke", "currentColor").attr("stroke-width", 2.5)
                .attr("x1", BAR_X).attr("x2", BAR_X);
            g.append("text").attr("class", "row-value").attr("x", AREA_COL_X).attr("y", ROW_H / 2 + 4)
                .attr("font-size", 13).attr("font-weight", 600).attr("fill", "currentColor");
            g.append("text").attr("class", "row-city").attr("x", CITY_COL_X).attr("y", ROW_H / 2 + 4)
                .attr("font-size", 13).attr("fill", "currentColor").attr("opacity", 0.8);
            return g;
        });

        rowSel.select("text.row-label").text(d => d.label);
        rowSel.select("text.row-n").text(d =>
            d.value === null ? "no school data" : `${d.n} school${d.n === 1 ? "" : "s"} with data`);
        rowSel.select("rect.bar").transition().duration(dur())
            .attr("width", d => (d.value === null ? 0 : d.scale(d.value)));
        rowSel.select("line.city-line").transition().duration(dur())
            .attr("opacity", d => (d.city === null ? 0 : 1))
            .attr("x1", d => BAR_X + (d.city === null ? 0 : d.scale(d.city)))
            .attr("x2", d => BAR_X + (d.city === null ? 0 : d.scale(d.city)));
        rowSel.select("text.row-value").text(d => (d.value === null ? "–" : d.fmt(d.value)));
        rowSel.select("text.row-city").text(d => (d.city === null ? "–" : d.fmt(d.city)));
    }

    // ---- scatterplot ----------------------------------------------------------
    function drawScatter() {
        const xm = metricByKey.get(state.x), ym = metricByKey.get(state.y);
        const stat = state.stat;
        const statName = STATS.find(s => s.key === stat).label.toLowerCase();
        const cityX = cityMap.get(xm.key)?.[stat], cityY = cityMap.get(ym.key)?.[stat];

        const pts = areas.map(a => ({
            community: a.community, x: valueOf(a, xm.key, stat), y: valueOf(a, ym.key, stat), n: a.n_schools,
        })).filter(d => d.x !== null && d.y !== null);

        const xMax = Math.max(d3.max(pts, d => d.x) ?? 0, isNum(cityX) ? cityX : 0) || 1;
        const yMax = Math.max(d3.max(pts, d => d.y) ?? 0, isNum(cityY) ? cityY : 0) || 1;
        const x = d3.scaleLinear().domain([0, xMax * 1.05]).nice().range([SC.l, W - SC.r]);
        const y = d3.scaleLinear().domain([0, yMax * 1.05]).nice().range([SC.H - SC.b, SC.t]);
        const r = d3.scaleSqrt().domain([1, d3.max(pts, d => d.n) || 1]).range([3.5, 9]);

        const tick = m => (m.fmt === pct ? (v => `${v}%`) : null);
        scSvg.select("g.axis-x").attr("transform", `translate(0,${SC.H - SC.b})`)
            .transition().duration(dur()).call(d3.axisBottom(x).ticks(6).tickFormat(tick(xm)));
        scSvg.select("g.axis-y").attr("transform", `translate(${SC.l},0)`)
            .transition().duration(dur()).call(d3.axisLeft(y).ticks(6).tickFormat(tick(ym)));

        scSvg.selectAll("text.axis-title").data([
            { id: "x", text: `${xm.label} (${statName} across schools)`, x: (SC.l + W - SC.r) / 2, y: SC.H - 14, rot: 0 },
            { id: "y", text: `${ym.label} (${statName})`, x: 18, y: (SC.t + SC.H - SC.b) / 2, rot: -90 },
        ], d => d.id).join("text")
            .attr("class", "axis-title").style("text-anchor", "middle").attr("font-size", 12).attr("fill", "currentColor")
            .attr("transform", d => `translate(${d.x},${d.y}) rotate(${d.rot})`).text(d => d.text);

        // Chicago-wide reference lines
        const refs = [
            { id: "x", v: cityX, x1: isNum(cityX) ? x(cityX) : 0, x2: isNum(cityX) ? x(cityX) : 0, y1: SC.t, y2: SC.H - SC.b,
              lx: isNum(cityX) ? x(cityX) + 5 : 0, ly: SC.t + 10, anchor: "start" },
            { id: "y", v: cityY, x1: SC.l, x2: W - SC.r, y1: isNum(cityY) ? y(cityY) : 0, y2: isNum(cityY) ? y(cityY) : 0,
              lx: W - SC.r - 4, ly: (isNum(cityY) ? y(cityY) : 0) - 5, anchor: "end" },
        ].filter(d => isNum(d.v));
        scSvg.select("g.refs").selectAll("line.ref").data(refs, d => d.id).join(
            enter => enter.append("line").attr("class", "ref").attr("stroke", "currentColor")
                .attr("stroke-width", 1.5).attr("stroke-dasharray", "5 4").attr("opacity", 0.7)
                .attr("x1", d => d.x1).attr("x2", d => d.x2).attr("y1", d => d.y1).attr("y2", d => d.y2),
            update => update,
            exit => exit.remove())
            .transition().duration(dur())
            .attr("x1", d => d.x1).attr("x2", d => d.x2).attr("y1", d => d.y1).attr("y2", d => d.y2);
        scSvg.select("g.refs").selectAll("text.ref-label").data(refs, d => d.id).join("text")
            .attr("class", "ref-label").attr("font-size", 11).attr("fill", "currentColor")
            .style("text-anchor", d => d.anchor)
            .text(d => `Chicago-wide ${statName}: ${(d.id === "x" ? xm : ym).fmt(d.v)}`)
            .transition().duration(dur()).attr("x", d => d.lx).attr("y", d => d.ly);

        // community areas (data join keyed by name, so dots glide when the axes change)
        const circles = scSvg.select("g.points").selectAll("circle.pt").data(pts, d => d.community).join(
            enter => enter.append("circle").attr("class", "pt")
                .attr("cx", d => x(d.x)).attr("cy", d => y(d.y)).attr("r", 0)
                .style("cursor", "pointer").call(e => e.append("title")),
            update => update,
            exit => exit.transition().duration(dur()).attr("r", 0).remove());
        circles.on("click", (e, d) => setNeighborhood(d.community));
        circles.select("title").text(d =>
            `${d.community}\n${xm.label}: ${xm.fmt(d.x)}\n${ym.label}: ${ym.fmt(d.y)}\n${d.n} schools`);
        const selected = d => d.community === state.neighborhood;
        circles.attr("fill", d => (selected(d) ? COLORS.area : COLORS.others))
            .attr("stroke", d => (selected(d) ? "currentColor" : "none")).attr("stroke-width", 1.5)
            .attr("fill-opacity", d => (selected(d) ? 1 : 0.6));
        circles.filter(selected).raise();
        circles.transition().duration(dur())
            .attr("cx", d => x(d.x)).attr("cy", d => y(d.y))
            .attr("r", d => r(d.n) * (selected(d) ? 1.5 : 1));

        // label for the selected area
        const sel = pts.filter(selected);
        scSvg.select("g.point-labels").selectAll("text.pt-label").data(sel, d => d.community).join("text")
            .attr("class", "pt-label").attr("font-size", 12).attr("font-weight", 600).attr("fill", "currentColor")
            .style("text-anchor", d => (x(d.x) > W - 160 ? "end" : "start"))
            .text(d => d.community)
            .attr("x", d => x(d.x) + (x(d.x) > W - 160 ? -14 : 14)).attr("y", d => y(d.y) - 12);
    }

    function drawAll() { drawCarceralIndex(); drawBars(); drawScatter(); }
    drawAll();
});