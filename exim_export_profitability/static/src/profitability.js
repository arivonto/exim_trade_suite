/** @odoo-module **/
import "@exim_workspace_ui/workspace";
import { proxy, onWillUnmount } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";

const PAGE = "export_profitability";
const Workspace = registry.category("actions").get("exim_workspace_ui.screen");
patch(Workspace.prototype, {
    setup() {
        super.setup();
        this.profitView = proxy({form:{}, result:null, error:"", busy:false, replace:false, saved:""});
        this._profitSeq=0;
        onWillUnmount(()=>{clearTimeout(this._profitTimer);this._profitSeq++;});
    },
    async load(page=this.state.page, id=this.state.id, payer="") {
        clearTimeout(this._profitTimer);
        this._profitSeq++;
        await super.load(page,id,payer);
        if(page!==PAGE || this.state.page!==PAGE || !this.state.data?.profitability)return;
        Object.assign(this.profitView,{form:{...this.state.data.profitability.defaults},result:null,error:"",busy:false,replace:false,saved:""});
        if(Number(this.profitView.form.price)>0 && (this.profitView.form.currency==="IDR"||Number(this.profitView.form.fx)>0))
            await this.profitPreview();
    },
    profitInput(key,value) {
        this.profitView.form[key]=value;
        this.profitView.saved="";
        this.profitView.result=null;
        clearTimeout(this._profitTimer);
        this._profitSeq++;
        this._profitTimer=setTimeout(()=>this.profitPreview(),350);
    },
    profitQuote(value) {
        return this.load(PAGE,value?Number(value):null);
    },
    profitExample() {
        const state=this.state.data.profitability;
        Object.assign(this.profitView,{form:{...state.example},result:null,error:"",replace:false,saved:""});
        this.profitPreview();
    },
    profitReset() {
        Object.assign(this.profitView,{form:{...this.state.data.profitability.defaults},result:null,error:"",replace:false,saved:""});
        return this.profitPreview();
    },
    async profitPreview() {
        if(this.state.page!==PAGE)return;
        clearTimeout(this._profitTimer);
        const seq=++this._profitSeq;
        this.profitView.busy=true;this.profitView.error="";
        try {
            const data=await this.orm.call("exim.workspace.ui","profitability_preview",[{...this.profitView.form}]);
            if(seq===this._profitSeq && this.state.page===PAGE)this.profitView.result=data;
        } catch(e) {
            if(seq===this._profitSeq){this.profitView.result=null;this.profitView.error=e.data?.message||e.message;}
        } finally {
            if(seq===this._profitSeq)this.profitView.busy=false;
        }
    },
    async profitRate() {
        const seq=++this._profitSeq;
        clearTimeout(this._profitTimer);
        this.profitView.busy=true;this.profitView.error="";
        try{
            const rate=await this.orm.call("exim.workspace.ui","profitability_stored_fx",[this.profitView.form.fx_date]);
            if(seq!==this._profitSeq||this.state.page!==PAGE)return;
            Object.assign(this.profitView.form,{fx:rate.rate,fx_reference:rate.reference});
            await this.profitPreview();
        }catch(e){if(seq===this._profitSeq)this.profitView.error=e.data?.message||e.message;}
        finally{if(seq===this._profitSeq)this.profitView.busy=false;}
    },
    async profitApply() {
        const q=this.state.data.profitability.quote;
        if(!q||!this.state.data.profitability.can_apply||this.profitView.busy)return;
        clearTimeout(this._profitTimer);
        this.profitView.busy=true;this.profitView.error="";
        try {
            const result=await this.orm.call("exim.workspace.ui","profitability_apply",[q.id,q.revision,{...this.profitView.form},this.profitView.replace]);
            await this.load("cost",result.id);
        } catch(e){this.profitView.error=e.data?.message||e.message;}
        finally {this.profitView.busy=false;}
    },
    profitPrint(){window.print();},
});
