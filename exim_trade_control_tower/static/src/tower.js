/** @odoo-module **/
import "@exim_workspace_ui/workspace";
import { onMounted, onWillUnmount, proxy } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";

const PAGE = "trade_control_tower";
const MOTION_PREF = "airiv.exim.control-tower.motion.v2";
const KPI = ["inbound", "outbound", "transfersLate", "documentsLate", "routingLate", "complete", "quotes"];
const Workspace = registry.category("actions").get("exim_workspace_ui.screen");

patch(Workspace.prototype, {
    setup() {
        super.setup();
        this._towerReduced = window.matchMedia("(prefers-reduced-motion: reduce)");
        let saved = null;
        try { saved = window.localStorage.getItem(MOTION_PREF); } catch { /* storage unavailable */ }
        this.towerView = proxy({
            warehouse: "", direction: "all", start: "", end: "", product: "",
            auto: false, busy: false, error: "", section: "all", stage: "",
            motionOverride: ["on", "off"].includes(saved) ? saved : null, reduced: this._towerReduced.matches,
            counters: {}, version: 0,
        });
        this._towerActive = false;
        this._towerEpoch = 0;
        const onPreference = (event) => {
            this.towerView.reduced = event.matches;
            if (!this.towerMotionEnabled() && this.state.data?.tower) this._towerAnimate(this.state.data.tower, false);
        };
        let timer;
        onMounted(() => {
            this._towerActive = true;
            this._towerReduced.addEventListener("change", onPreference);
            timer = setInterval(() => {
                if (this.towerView.auto && !document.hidden && !this.state.busy && this.state.page === PAGE) {
                    this.towerRefresh();
                }
            }, 45000);
        });
        onWillUnmount(() => {
            this._towerActive = false;
            this._towerEpoch++;
            cancelAnimationFrame(this._towerFrame);
            this._towerReduced.removeEventListener("change", onPreference);
            clearInterval(timer);
        });
    },
    async load(page=this.state.page, id=this.state.id, payer="") {
        if (page !== PAGE) {
            this._towerEpoch++;
            cancelAnimationFrame(this._towerFrame);
        }
        await super.load(page, id, payer);
        if (page === PAGE && this.state.page === PAGE && this.state.data?.tower) {
            this._towerAnimate(this.state.data.tower, true);
        }
    },
    go(key) {
        if (key === PAGE && this.state.page !== PAGE) {
            Object.assign(this.towerView, {
                warehouse: "", direction: "all", start: "", end: "", product: "",
                auto: false, error: "", section: "all", stage: "", counters: {},
            });
        }
        return super.go(key);
    },
    towerMotionEnabled() {
        return this.towerView.motionOverride === null ? !this.towerView.reduced : this.towerView.motionOverride === "on";
    },
    towerToggleMotion() {
        // A deliberate click may override the system default for this dashboard only.
        this.towerView.motionOverride = this.towerMotionEnabled() ? "off" : "on";
        try { window.localStorage.setItem(MOTION_PREF, this.towerView.motionOverride); } catch { /* storage unavailable */ }
        this._towerAnimate(this.state.data?.tower, this.towerMotionEnabled());
    },
    _towerValues(dashboard) {
        return {
            inbound: dashboard.transfers?.incoming, outbound: dashboard.transfers?.outgoing,
            transfersLate: dashboard.transfers?.late, documentsLate: dashboard.documents?.overdue,
            routingLate: dashboard.freight?.late_legs, complete: dashboard.transfers?.completed,
            quotes: dashboard.orders.quotes,
        };
    },
    _towerAnimate(dashboard, animate=true, prev=null) {
        if (!dashboard) return;
        cancelAnimationFrame(this._towerFrame);
        const names = this._towerValues(dashboard);
        const before = prev ? this._towerValues(prev) : {};
        const exact = Object.fromEntries(KPI.filter(k => Number.isFinite(names[k])).map(k => [k, names[k]]));
        const motion = animate && this.towerMotionEnabled() && this._towerActive;
        if (!motion) {
            this.towerView.counters = exact;
            return;
        }
        const start = performance.now();
        const step = (now) => {
            if (!this._towerActive || this.state.page !== PAGE || !this.towerMotionEnabled()) return;
            const t = Math.min(1, Math.max(0, (now - start) / 440));
            const eased = 1 - Math.pow(1 - t, 3);
            for (const k of Object.keys(exact)) {
                const initial = Number.isFinite(before[k]) ? before[k] : 0;
                this.towerView.counters[k] = Math.round(initial + (exact[k] - initial) * eased);
            }
            if (t < 1) this._towerFrame = requestAnimationFrame(step);
        };
        this._towerFrame = requestAnimationFrame(step);
    },
    towerDigits(key, actual) {
        return this.towerNumber(this.towerView.counters[key] ?? actual);
    },
    towerSet(key, value) {
        this.towerView[key] = value;
    },
    async towerRefresh() {
        const view = this.towerView;
        if (view.busy || this.state.busy || this.state.page !== PAGE) return;
        const epoch = ++this._towerEpoch;
        const prior = this.state.data.tower;
        view.busy = true;
        view.error = "";
        try {
            const result = await this.orm.call("exim.workspace.ui", "get_trade_control_tower", [
                view.warehouse ? Number(view.warehouse) : null, view.direction,
                view.start || null, view.end || null, view.product,
            ]);
            if (this._towerActive && this._towerEpoch === epoch && this.state.page === PAGE) {
                this.state.data.tower = result;
                view.version++;
                this._towerAnimate(result, true, prior);
            }
        } catch (err) {
            if (this._towerActive && this._towerEpoch === epoch && this.state.page === PAGE) {
                view.error = err.data?.message || err.message;
            }
        } finally { view.busy = false; }
    },
    async towerOpen(target, id) {
        if (this.state.busy || this.towerView.busy) return;
        if (target !== "native_transfer" && target !== "stock") return this.load(target, id);
        this.towerView.busy = true;
        this.towerView.error = "";
        try {
            const result = await this.orm.call("exim.workspace.ui", "open_trade_control_source", [
                target, id, this.state.data.tower.stock?.warehouse_id || null,
            ]);
            if (this._towerActive && this.state.page === PAGE) await this.action.doAction(result);
        } catch (err) {
            if (this._towerActive && this.state.page === PAGE) this.towerView.error = err.data?.message || err.message;
        } finally { this.towerView.busy = false; }
    },
    towerAlerts(dashboard) {
        return dashboard.alerts.filter((row) => this.towerView.section === "all" || row.tone === this.towerView.section);
    },
    towerDocs(dashboard) {
        return dashboard.alerts.filter((row) => row.category === "Documents").slice(0, 1);
    },
    towerFreightRows(dashboard) {
        return dashboard.freight_rows.filter((row) => !this.towerView.stage || row.status === this.towerView.stage);
    },
    towerChooseStage(stage) {
        this.towerView.stage = this.towerView.stage === stage ? "" : stage;
    },
    towerPercent(row, series) {
        const max = Math.max(0, ...series.map(item => item.amount));
        return max ? Number(row.amount) / max * 100 : 0;
    },
    towerNumber(value) {
        return Intl.NumberFormat(undefined, { maximumFractionDigits: 8 }).format(value);
    },
});
