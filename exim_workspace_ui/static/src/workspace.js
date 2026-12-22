/** @odoo-module **/
import { Component, onMounted, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

class EximWorkspace extends Component {
    static template = "exim_workspace_ui.Workspace";
    props = useProps();
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = proxy({ data:null, page:"desk", id:null, filter:"", payer:"", value:"", busy:false, error:"", my:false, status:"", since:"" });
        this.steps = ["Inquiry","Quotation","Approval","Shipment","Payment"];
        const favicon = "/exim_workspace_ui/static/description/favicon.png?v=2";
        let ownedIcon, previousIcon;
        onMounted(() => {
            ownedIcon = document.head.querySelector('link[rel~="icon"]');
            if (!ownedIcon) {
                ownedIcon = document.createElement("link");
                ownedIcon.rel = "icon";
                ownedIcon.dataset.eximFavicon = "temporary";
                document.head.appendChild(ownedIcon);
            }
            previousIcon = {href: ownedIcon.getAttribute("href"), type: ownedIcon.getAttribute("type")};
            ownedIcon.setAttribute("href", favicon);
            ownedIcon.setAttribute("type", "image/png");
        });
        onWillUnmount(() => {
            if (!ownedIcon || ownedIcon.getAttribute("href") !== favicon) return;
            if (ownedIcon.dataset.eximFavicon === "temporary") {
                ownedIcon.remove();
            } else {
                for (const [key, value] of Object.entries(previousIcon)) {
                    if (value === null) ownedIcon.removeAttribute(key);
                    else ownedIcon.setAttribute(key, value);
                }
            }
        });
        onWillStart(() => {
            const qp = new URLSearchParams(window.location.search);
            const page = qp.get("exim_page");
            const id = Number(qp.get("exim_id"));
            const details = ["inquiry","quote","cost","approval","order","complete","shipment","actuals","invoice","payment","credit_buyer","trade_finance_case","tariff_case","advanced_freight_case"];
            const validLink = details.includes(page) && Number.isSafeInteger(id) && id > 0;
            return this.load(this.props.action.params?.page || (validLink ? page : "desk"),
                             this.props.action.params?.ident || (validLink ? id : null));
        });
    }
    async load(page=this.state.page,id=this.state.id,payer="") {
        this.state.busy=true;
        this.state.error="";
        try {
            const data = await this.orm.call("exim.workspace.ui","get_screen",[page,id,this.state.filter,payer]);
            this.state.data=data;
            this.state.page=data.page || page;
            this.state.id=data.ident ?? id;
            this.state.payer=payer;
            this.state.value=data.input?.value || "";
            this.el?.querySelector(".exim-main")?.scrollTo(0,0);
        } catch(err) {
            this.state.error=err.data?.message || err.message;
        } finally { this.state.busy=false; }
    }
    go(key) {
        this.state.filter="";
        this.state.my=false;
        this.state.status="";
        this.state.since="";
        return this.load(key,null);
    }
    queues() {
        return [...new Set(this.state.data.queue.map(row=>row.status))].sort();
    }
    rows() {
        const data=this.state.data;
        return data.queue.filter(row=>(!this.state.my || row.owner===data.role)
            && (!this.state.status || row.status===this.state.status)
            && (!this.state.since || row.date>=this.state.since));
    }
    tone(status) {
        return /pending|requires|draft|await|booked|partial|planned|changes|not ready|no outbound|overdue hold|credit limit exceeded|review invoice allocation|review exchange rate|credit review|expired|expiring|submitted|amendment|review accounting evidence|expired|missing|late|delayed|over capacity|unverified|waiting|variance|finance review/i.test(status) ? "warn" : "";
    }
    async perform(key) {
        if (this.state.busy) return;
        if (key.startsWith("screen:")) return this.load(key.slice(7),this.state.id);
        if (key.startsWith("compare:")) return this.load("cost",this.state.id,key.slice(8));
        this.state.busy=true;
        this.state.error="";
        try {
            const input=this.state.data.input;
            const payload=input?{[input.name]:this.state.value}:{};
            const result=await this.orm.call("exim.workspace.ui","run_step",[this.state.page,this.state.id,key,payload]);
            if (result?.type === "ir.actions.client" && result.tag === "exim_workspace_ui.screen") {
                await this.load(result.params.page,result.params.ident);
            } else if (result?.type) {
                const views = (result.view_mode || "form").split(",").map(v=>[false,v.trim()]);
                const action = result.type === "ir.actions.act_window" ? {...result,target:"new",views:result.views || views} : result;
                await this.action.doAction(action, {onClose:()=>this.load(this.state.page,this.state.id,this.state.payer)});
            } else {
                await this.load();
            }
        } catch(err) {
            this.state.error=err.data?.message || err.message;
        } finally { this.state.busy=false; }
    }
}
registry.category("actions").add("exim_workspace_ui.screen",EximWorkspace);

