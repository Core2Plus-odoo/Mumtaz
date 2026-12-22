import { Component, onMounted, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const NAVY = "#1e2842";
const ORANGE = "#f69e22";
const PALETTE = [NAVY, ORANGE, "#3d6fb4", "#1b8a5a", "#8a5cc2", "#c2463d", "#4aa3a2", "#b7791f", "#64748b", "#d16ba5"];

// One chart: a horizontal bar list, a doughnut or a line, drawn with the Chart.js Odoo ships.
class InsightsChart extends Component {
    static template = "faizy_insights.Chart";
    static props = { chart: Object, kind: String, onOpen: { type: Function, optional: true } };

    setup() {
        this.canvas = useRef("canvas");
        onMounted(() => this.draw());
        onWillUnmount(() => this.chart && this.chart.destroy());
    }

    get empty() {
        return !this.props.chart.rows.some((row) => row.value);
    }

    draw() {
        if (this.empty || !this.canvas.el) {
            return;
        }
        const rows = this.props.chart.rows;
        const kind = this.props.kind;
        const line = kind === "line";
        const doughnut = kind === "doughnut";
        this.chart = new Chart(this.canvas.el, {
            type: line ? "line" : doughnut ? "doughnut" : "bar",
            data: {
                // Long names are shortened on the axis; the tooltip keeps the full one.
                labels: rows.map((row) => (row.label.length > 26 ? row.label.slice(0, 25) + "…" : row.label)),
                datasets: [{
                    data: rows.map((row) => row.value),
                    backgroundColor: line ? "rgba(246, 158, 34, 0.15)" : doughnut ? PALETTE : NAVY,
                    borderColor: line ? ORANGE : doughnut ? "#ffffff" : NAVY,
                    borderWidth: line ? 2 : doughnut ? 2 : 0,
                    borderRadius: line || doughnut ? 0 : 4,
                    fill: line,
                    tension: 0.3,
                    pointRadius: line ? 3 : 0,
                    maxBarThickness: 22,
                }],
            },
            options: {
                indexAxis: kind === "bar" ? "y" : "x",
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: doughnut, position: "right" },
                    tooltip: { callbacks: { title: (items) => (items.length ? rows[items[0].dataIndex].label : "") } },
                },
                scales: doughnut ? {} : {
                    x: { beginAtZero: true, ticks: { precision: 0 }, grid: { display: kind !== "bar" ? false : true } },
                    y: { beginAtZero: true, ticks: { precision: 0 }, grid: { display: kind === "bar" ? false : true } },
                },
                onClick: (_event, hit) => {
                    const row = hit.length ? rows[hit[0].index] : null;
                    if (row && row.domain && this.props.onOpen) {
                        this.props.onOpen(this.props.chart.title + ": " + row.label, this.props.chart.model, row.domain);
                    }
                },
            },
        });
    }
}

export class FaizyInsights extends Component {
    static template = "faizy_insights.Dashboard";
    static components = { InsightsChart };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ days: 30, data: null, loading: true, error: "" });
        this.open = this.open.bind(this);
        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            await this.load();
        });
    }

    async load() {
        this.state.loading = true;
        this.state.error = "";
        try {
            // A fresh object each time, so every chart is drawn again for the new period.
            this.state.data = await this.orm.call("faizy.insights", "get_data", [], { days: this.state.days });
        } catch (error) {
            this.state.error = (error && error.data && error.data.message) || "Insights could not be loaded.";
        }
        this.state.loading = false;
    }

    async setDays(days) {
        this.state.days = days;
        await this.load();
    }

    periodLabel(days) {
        return days === 365 ? "12 months" : days + " days";
    }

    change(kpi) {
        if (kpi.previous === null || kpi.previous === undefined || kpi.value === null) {
            return null;
        }
        const diff = kpi.value - kpi.previous;
        return { diff, up: diff > 0, down: diff < 0, text: (diff > 0 ? "+" : "") + diff + " vs previous period" };
    }

    open(name, model, domain) {
        this.action.doAction({
            type: "ir.actions.act_window", name, res_model: model, domain,
            views: [[false, "list"], [false, "form"]], target: "current",
        });
    }

    openCustomer(id) {
        this.action.doAction({
            type: "ir.actions.act_window", res_model: "res.partner", res_id: id,
            views: [[false, "form"]], target: "current",
        });
    }
}

registry.category("actions").add("faizy_insights.dashboard", FaizyInsights);
