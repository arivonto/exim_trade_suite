/** @odoo-module **/

import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

class EximQuoteReview extends Component {
    static template = "exim_quote_review.QuoteReview";
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = proxy({ quote: null, busy: false, error: "" });
        this.orderId = this.props.action.params.order_id;
        onWillStart(async () => {
            try {
                this.state.quote = await this.orm.call("sale.order", "get_exim_quote_review", [[this.orderId]]);
            } catch (error) {
                this.state.error = error.data?.message || error.message;
            }
        });
    }

    money(value) {
        return Intl.NumberFormat("en-US", {
            style: "currency", currency: this.state.quote.currency,
            currencyDisplay: "narrowSymbol",
        }).format(value);
    }

    quantity(value) {
        return Intl.NumberFormat("en-US", { maximumFractionDigits: 6 }).format(value);
    }

    async requestApproval() {
        if (this.state.busy || !this.state.quote.review_allowed || !this.state.quote.costs_complete) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            this.state.quote = await this.orm.call("sale.order", "action_exim_request_approval", [[this.orderId]]);
            this.notification.add("Finance review task created.", { type: "success" });
        } catch (error) {
            this.state.error = error.data?.message || error.message;
        } finally {
            this.state.busy = false;
        }
    }

    openQuotations() {
        return this.action.doAction("sale.action_quotations", { clearBreadcrumbs: true });
    }

    backToQuote() {
        return this.action.doAction({
            type: "ir.actions.act_window", name: "Quotation", res_model: "sale.order",
            res_id: this.orderId, views: [[false, "form"]], target: "current",
        });
    }
}

registry.category("actions").add("exim_quote_review.screen", EximQuoteReview);
