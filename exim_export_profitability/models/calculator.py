"""Independent, deterministic IDR-first estimate. No statutory rates or external calls."""
from decimal import Decimal, localcontext, ROUND_CEILING
from datetime import date
import re

D = Decimal
ZERO = D(0)
TERMS = {
    "EXW": "Seller provides suitably packed goods at the named place; buyer arranges onward transport and clearance.",
    "FCA": "Seller bears packing, export clearance and delivery to the named carrier. Enter only agreed origin charges.",
    "FOB": "Seller bears origin costs up to loading on board. Sea carriage only.",
    "CFR": "FOB plus international freight. Insurance and import costs are not allocated to seller.",
    "CIF": "CFR plus international cargo insurance. Sea carriage only.",
    "CPT": "FCA plus carriage to the named destination.",
    "CIP": "CPT plus cargo insurance.",
    "DAP": "Seller bears carriage and delivery to destination; import duty and clearance are not seller costs.",
    "DDP": "Seller models delivery, import clearance, duty and destination VAT/GST; check destination rules.",
}
MODES = ["Sea LCL", "Sea FCL", "Air freight"]
UNITS = ["kg", "ton", "pack", "pcs", "other"]
ORIGIN = [
    ("cogs","COGS / local production","IDR"),("packaging","Export packaging","IDR"),
    ("trucking","Trucking to port","IDR"),("documents","Documents & certification","IDR"),
    ("clearance","Customs clearance / PEB","IDR"),("terminal","Terminal handling","IDR"),
]
EXTRAS = [
    ("warehouse","Warehouse / storage","IDR"),("stuffing","Container stuffing","IDR"),
    ("survey","Survey / inspection","IDR"),("phytosanitary","Phytosanitary / health certificate","IDR"),
    ("fumigation","Fumigation","IDR"),("coo","Certificate of Origin / SKA","IDR"),
]
LOGISTICS = [
    ("shipment_units","Chargeable CBM / containers / kg","unit"),("freight_rate","Rate per chargeable unit","IDR"),
    ("insurance","International insurance","IDR"),("destination_delivery","Destination delivery (DAP/DDP)","IDR"),
    ("destination_clearance","Import clearance (DDP)","IDR"),("verified_freight","Verified port quote (total, optional)","IDR"),
]
PAYMENTS = [
    ("ppn_export","Non-recoverable export VAT cost","%"),("other_tax","Other Indonesian tax / levy","%"),
    ("destination_duty","Destination import duty (DDP)","%"),("destination_gst","Destination GST / VAT (DDP)","%"),
    ("bank_fee","Bank / payment fee","%"),("fixed_costs","Fixed costs / overhead","IDR"),
    ("provider_fee","Payment provider fee","%"),("provider_fixed","Fixed provider fee","IDR"),
    ("fx_spread","Cross-border / FX fee","%"),("supplier_dp","Supplier down payment","%"),
    ("buyer_dp","Buyer down payment","%"),("cash_buffer","Cash buffer","%"),("target_margin","Target margin","%"),
]
TAX_EXTRAS=[("export_duty","Export duty / bea keluar","%"),("pph22","Non-recoverable PPh 22 cost","%"),("export_duty_base","Verified export duty assessment base","IDR"),("destination_duty_base","Verified DDP import duty assessment base","IDR"),("destination_gst_base","Verified DDP VAT/GST assessment base incl. applicable duty","IDR")]
NUMERIC = {k: u for k,_,u in ORIGIN+EXTRAS+LOGISTICS+PAYMENTS+TAX_EXTRAS}
NUMERIC.update(quantity="quantity",price="currency/unit",fx="IDR/USD")
TEXT = {"fx_reference":90,"fx_date":10,"freight_reference":120,"origin_port":80,"destination_port":80,"evidence":120}
ENUMS = {"incoterm":list(TERMS),"mode":MODES,"unit":UNITS,"currency":["USD","IDR"],
         "supplier_base_mode":["All entered origin costs","Seller-borne origin costs"],
         "provider":["Manual / bank transfer","Other provider (manual fees)"]}
class EstimateError(ValueError): pass

def defaults(today):
    out={k:"0" for k in NUMERIC}
    out.update({k:"" for k in TEXT})
    out.update(quantity="1000",price="0",fx="0",unit="kg",currency="USD",incoterm="FOB",mode="Sea FCL",
               shipment_units="1",supplier_dp="50",buyer_dp="30",cash_buffer="10",target_margin="20",
               supplier_base_mode="All entered origin costs",provider="Manual / bank transfer",fx_date=str(today))
    return out

def example(today):
    f=defaults(today)
    f.update(price="4.50",fx="16000",fx_reference="FICTIONAL example rate",incoterm="CIF",
             cogs="38000000",packaging="1000000",trucking="700000",documents="300000",clearance="500000",
             terminal="600000",warehouse="250000",stuffing="400000",survey="150000",phytosanitary="200000",
             fumigation="250000",coo="150000",mode="Sea LCL",shipment_units="2",freight_rate="2500000",
             insurance="400000",bank_fee="0.5",fixed_costs="1500000",origin_port="Example Indonesian port",
             destination_port="Example destination port",evidence="FICTIONAL training scenario")
    return f

def sanitize(raw,today):
    if type(raw) is not dict or set(raw)-set(defaults(today)):
        raise EstimateError("Invalid estimate fields.")
    f=defaults(today)|raw
    vals={}
    for k,unit in NUMERIC.items():
        v=f[k]
        if not isinstance(v,str) or not re.fullmatch(r"[0-9]{1,15}(\.[0-9]{1,10})?",v):
            raise EstimateError(f"{k.replace('_',' ').title()}: use a nonnegative decimal without grouping separators.")
        n=D(v)
        cap=D(100) if unit=="%" else D("1000000") if k=="fx" else D("1e9") if k in ("quantity","shipment_units","price") else D("1e15")
        if n>cap: raise EstimateError(f"{k.replace('_',' ').title()}: input is outside the supported range.")
        vals[k]=n
    for k,maximum in TEXT.items():
        if not isinstance(f[k],str) or len(f[k])>maximum or any(ord(c)<32 for c in f[k]):
            raise EstimateError(f"Invalid {k.replace('_',' ')}.")
        f[k]=f[k].strip()
    for k,options in ENUMS.items():
        if f[k] not in options: raise EstimateError(f"Invalid {k.replace('_',' ')}.")
    if vals["quantity"]<=0 or vals["price"]<=0: raise EstimateError("Quantity and buyer price must be positive.")
    if f["currency"]=="USD" and vals["fx"]<=0: raise EstimateError("Enter a positive IDR per USD reference rate.")
    if f["incoterm"] in ("FOB","CFR","CIF") and f["mode"]=="Air freight":
        raise EstimateError("FOB, CFR and CIF are sea terms. Select FCA, CPT or CIP for air freight.")
    if f["mode"]=="Sea FCL" and vals["shipment_units"]!=vals["shipment_units"].to_integral_value():
        raise EstimateError("FCL container count must be a whole number.")
    if vals["export_duty"] and vals["export_duty_base"]<=0: raise EstimateError("Enter the reviewed export duty assessment base.")
    if f["incoterm"]=="DDP":
        if vals["destination_duty"] and vals["destination_duty_base"]<=0: raise EstimateError("Enter the reviewed DDP import duty assessment base.")
        if vals["destination_gst"] and vals["destination_gst_base"]<=0: raise EstimateError("Enter the reviewed DDP VAT/GST assessment base including applicable duty.")
    elif vals["destination_duty"] or vals["destination_gst"]:
        raise EstimateError("Destination duty and VAT/GST are seller estimates only for DDP; clear them for other terms.")
    if vals["verified_freight"] and not f["freight_reference"]: raise EstimateError("Enter the verified freight quotation reference.")
    try:
        day=date.fromisoformat(f["fx_date"])
        if day>today: raise ValueError()
    except ValueError: raise EstimateError("Select a valid valuation/rate date no later than today.") from None
    return f, vals

def calculate(raw,today):
    f,v=sanitize(raw,today)
    with localcontext() as ctx:
        ctx.prec=38
        term=f["incoterm"]; fx=v["fx"] if f["currency"]=="USD" else D(1)
        pct=lambda key: v[key]/100
        revenue=v["quantity"]*v["price"]*fx
        rows=[]
        def row(code,label,amount,stage,paid="seller",behavior="variable"):
            rows.append(dict(code=code,label=label,amount=amount,stage=stage,party=paid,behavior=behavior))
        # Physical responsibility is separate from payment/overhead and cash-flow assumptions.
        for key,label,_ in ORIGIN:
            paid="seller" if key in ("cogs","packaging") or (term!="EXW" and (key!="terminal" or term not in ("FCA","CPT","CIP"))) else "buyer"
            row(key,label,v[key],"exw" if key in ("cogs","packaging") else "fob",paid)
        for key,label,_ in EXTRAS:row(key,label,v[key],"fob","seller" if term!="EXW" else "buyer")
        seller_origin=sum(r["amount"] for r in rows if r["party"]=="seller")
        all_origin=sum(r["amount"] for r in rows)
        freight=v["verified_freight"] or v["shipment_units"]*v["freight_rate"]
        carriage=term in ("CFR","CIF","CPT","CIP","DAP","DDP")
        insured=term in ("CIF","CIP")
        if carriage and not v["verified_freight"] and v["shipment_units"]<=0:
            raise EstimateError("Enter positive chargeable freight units or a verified total quote.")
        row("freight","International freight",freight,"cfr","seller" if carriage else "buyer")
        row("insurance","International insurance",v["insurance"],"cif","seller" if insured else "buyer")
        commercial=seller_origin+(freight if carriage else 0)+(v["insurance"] if insured else 0)
        ddp=term=="DDP";delivery=term in ("DAP","DDP")
        row("destination_delivery","Destination delivery",v["destination_delivery"],"landed","seller" if delivery else "buyer")
        row("destination_clearance","Destination clearance",v["destination_clearance"],"landed","seller" if ddp else "buyer")
        duty=v["destination_duty_base"]*pct("destination_duty") if ddp else ZERO
        dest_vat=v["destination_gst_base"]*pct("destination_gst") if ddp else ZERO
        row("destination_duty","Modeled destination import duty",duty,"landed")
        row("destination_gst","Modeled destination VAT/GST",dest_vat,"landed")
        for k,label in [("bank_fee","Bank / payment fee"),("provider_fee","Payment provider fee"),("fx_spread","Cross-border / FX fee"),("ppn_export","Non-recoverable export VAT cost"),("pph22","Non-recoverable PPh 22 cost"),("other_tax","Other Indonesian tax / levy")]:
            row(k,label,revenue*pct(k),"none")
        row("export_duty","Modeled export duty",v["export_duty_base"]*pct("export_duty"),"none","buyer" if term=="EXW" else "seller")
        row("provider_fixed","Fixed provider fee",v["provider_fixed"],"none",behavior="fixed")
        row("fixed_costs","Fixed costs / overhead",v["fixed_costs"],"none",behavior="fixed")
        seller=sum(r["amount"] for r in rows if r["party"]=="seller")
        profit=revenue-seller
        fixed=v["fixed_costs"]+v["provider_fixed"]
        variable=seller-fixed
        unit_contribution=v["price"]*fx-variable/v["quantity"]
        break_even=None if unit_contribution<=0 else int((fixed/unit_contribution).to_integral_value(rounding=ROUND_CEILING))
        dp_base=all_origin if f["supplier_base_mode"]=="All entered origin costs" else seller_origin
        supplier=dp_base*pct("supplier_dp");buyer=revenue*pct("buyer_dp");buffer=supplier*pct("cash_buffer")
        linked=sum(pct(k) for k in ("bank_fee","provider_fee","fx_spread","ppn_export","pph22","other_tax"))
        denominator=1-linked-pct("target_margin")
        fixed_price_cost=seller-revenue*linked
        target_price=(fixed_price_cost/denominator/v["quantity"]/fx) if denominator>0 else None
        return f, dict(revenue=revenue,seller_cost=seller,profit=profit,margin=profit/revenue*100,
                       unit_cost=seller/v["quantity"],foreign_revenue=v["quantity"]*v["price"],freight_calculated=freight,
                       freight_insurance=(freight if carriage else 0)+(v["insurance"] if insured else 0),
                       seller_origin=seller_origin,commercial_cost=commercial,supplier_base=dp_base,
                       supplier_dp=supplier,buyer_dp=buyer,cash_buffer=buffer,required_buyer_dp=supplier+buffer,
                       cash_exposure=supplier+buffer-buyer,target_price=target_price,break_even=break_even,rows=rows)
