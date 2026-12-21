/** @odoo-module **/
import "@exim_workspace_ui/workspace";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";

const workspace = registry.category("actions").get("exim_workspace_ui.screen");
patch(workspace.prototype, {
    submitMarginFilters(event) {
        const filters = Object.fromEntries(new FormData(event.currentTarget));
        return this.load("margin_report", null, filters);
    },
    clearMarginFilters(event) {
        event.currentTarget.form?.reset();
        for (const input of event.currentTarget.form?.elements || []) {
            if (input.tagName === "INPUT") input.value = "";
        }
        return this.go("margin_report");
    },
});
