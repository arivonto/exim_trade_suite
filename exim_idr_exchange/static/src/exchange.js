/** @odoo-module **/
import "@exim_workspace_ui/workspace";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";

const workspace = registry.category("actions").get("exim_workspace_ui.screen");
patch(workspace.prototype, {
    submitEximFx(event) {
        return this.load("idr_exchange", null, Object.fromEntries(new FormData(event.currentTarget)));
    },
    toggleEximKmk(event) {
        event.currentTarget.form.querySelector(".exim-kmk-fields").hidden = event.currentTarget.value !== "kmk";
    },
    printEximTaxWorksheet() {
        const tax = this.state.data.idr_result.tax;
        if (!tax || this.state.error || this.state.busy) return;
        const frame = document.createElement("iframe");
        frame.style.cssText = "position:fixed;left:0;top:0;width:1px;height:1px;border:0;opacity:0";
        frame.title = "Lembar kerja kurs pajak untuk dicetak";
        document.body.append(frame);
        const doc = frame.contentDocument;
        doc.documentElement.lang = "id";
        doc.title = "Lembar Kerja Konversi Kurs Pajak";
        const style = doc.createElement("style");
        style.textContent = "@page{size:A4;margin:18mm}body{font:12pt/1.45 Arial;color:#19332b}h1{font-size:23pt}dl{border-top:2px solid #174f3e}dt{font-weight:bold;margin-top:1em}dd{margin-left:0}";
        doc.head.append(style);
        const title = doc.createElement("h1");
        title.textContent = tax.title;
        const notice = doc.createElement("p");
        notice.textContent = tax.notice;
        const list = doc.createElement("dl");
        for (const [label,value] of tax.rows) {
            const key = doc.createElement("dt");
            const item = doc.createElement("dd");
            key.textContent = label;
            item.textContent = value;
            list.append(key,item);
        }
        doc.body.append(title,notice,list);
        frame.contentWindow.addEventListener("afterprint", () => frame.remove(), {once:true});
        frame.contentWindow.focus();
        frame.contentWindow.print();
    },
});
