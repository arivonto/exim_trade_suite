from datetime import datetime, timedelta
import base64

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestTradeControlTower(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other = cls.env["res.company"].create({"name": "G15 unrelated company"})
        def staff(login, *groups):
            return cls.env["res.users"].with_context(no_reset_password=True).create({
                "name": login, "login": login, "tz": "Asia/Jakarta",
                "company_id": cls.company.id, "company_ids": [Command.set((cls.company | cls.other).ids)],
                "group_ids": [Command.set([cls.env.ref(x).id for x in ("base.group_user", *groups)])],
            })
        cls.ops = staff("g15-test-ops", "exim_export_operations.group_exim_operations")
        cls.sales = staff("g15-test-sales", "sales_team.group_sale_salesman")
        cls.finance = staff("g15-test-finance", "exim_quote_review.group_exim_finance", "account.group_account_invoice")
        cls.unassigned = staff("g15-test-finance-unassigned", "exim_quote_review.group_exim_finance", "account.group_account_invoice")
        cls.portal = cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "G15 portal", "login": "g15-test-portal", "company_id": cls.company.id,
            "company_ids": [Command.set(cls.company.ids)], "group_ids": [Command.set([cls.env.ref("base.group_portal").id])],
        })
        cls.company.exim_finance_user_id = cls.finance
        warehouses = cls.env["stock.warehouse"]
        cls.wh = warehouses.search([("company_id", "=", cls.company.id)], limit=1)
        if not cls.wh:
            cls.wh = warehouses.create({"name": "G15 Stock", "code": "G15", "company_id": cls.company.id})
        cls.wh_other = warehouses.search([("company_id", "=", cls.other.id)], limit=1)
        if not cls.wh_other:
            cls.wh_other = warehouses.with_company(cls.other).create({"name": "G15 Other", "code": "GOT", "company_id": cls.other.id})
        cls.product = cls.env["product.product"].create({"name": "G15 fixture cargo", "default_code": "G15-QA-CARGO",
            "type": "consu", "is_storable": True, "invoice_policy": "order", "taxes_id": [Command.clear()]})
        qmodel = cls.env["stock.quant"]
        qmodel._update_available_quantity(cls.product, cls.wh.lot_stock_id, 20)
        qmodel.with_company(cls.other)._update_available_quantity(cls.product, cls.wh_other.lot_stock_id, 99)
        cls.pending, cls.approved = cls.env["sale.order"].with_user(cls.sales).create([{
            "partner_id": cls.partner_a.id, "company_id": cls.company.id, "warehouse_id": cls.wh.id,
            "exim_trade_term": "FOB Jakarta", "exim_route": "Fictional G15 route",
            "exim_goods_cost": 400, "exim_origin_cost": 100, "exim_costs_complete": True,
            "order_line": [Command.create({"product_id": cls.product.id, "product_uom_qty": 4,
                                           "price_unit": 2000, "tax_ids": [Command.clear()]})],
        } for _ in range(2)])
        cls.pending.action_exim_submit_review()
        cls.approved.action_exim_submit_review()
        cls.approved.with_user(cls.finance).action_exim_finance_approve()
        cls.approved.action_confirm()
        cls.pick = cls.approved.picking_ids.filtered(lambda x: x.picking_type_code == "outgoing")
        cls.past = fields.Datetime.now()-timedelta(days=4)
        cls.pick.sudo().scheduled_date = cls.past
        cls.model = cls.env["exim.workspace.ui"]
        cls.tower = cls.model.with_user(cls.ops).with_context(allowed_company_ids=(cls.company | cls.other).ids)
        cls.next_day = (fields.Date.context_today(cls.tower) + timedelta(days=1)).isoformat()
        cls._make_receipt(cls.wh, "G15 incoming local")
        cls.foreign_receipt = cls._make_receipt(cls.wh_other, "G15 incoming other")

    @classmethod
    def _make_receipt(cls, warehouse, ref):
        source = warehouse.in_type_id.default_location_src_id
        return cls.env["stock.picking"].with_company(warehouse.company_id).create({
            "origin": ref, "picking_type_id": warehouse.in_type_id.id, "location_id": source.id,
            "location_dest_id": warehouse.lot_stock_id.id, "company_id": warehouse.company_id.id,
            "scheduled_date": cls.past,
        })

    def test_scope_filters_fresh_stock_and_native_readonly_link(self):
        first = self.tower.get_trade_control_tower(self.wh.id, product_term="G15-QA")
        rows = first["stock"]["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["on_hand"], 20)
        self.assertEqual(rows[0]["free"], rows[0]["on_hand"]-rows[0]["reserved"])
        self.assertEqual(rows[0]["uom"], self.product.uom_id.name)
        self.assertIn(self.wh.id, [w["id"] for w in first["warehouses"]])
        self.assertNotIn(self.wh_other.id, [w["id"] for w in first["warehouses"]])
        self.env["stock.quant"]._update_available_quantity(self.product, self.wh.lot_stock_id, 5)
        self.assertEqual(self.tower.get_trade_control_tower(self.wh.id, product_term="G15-QA")["stock"]["rows"][0]["on_hand"], 25)
        outbound = self.tower.get_trade_control_tower(self.wh.id, "outgoing")
        inbound = self.tower.get_trade_control_tower(self.wh.id, "incoming")
        self.assertGreaterEqual(outbound["transfers"]["outgoing"], 1)
        self.assertEqual(outbound["transfers"]["incoming"], 0)
        self.assertGreaterEqual(inbound["transfers"]["incoming"], 1)
        self.assertEqual(inbound["transfers"]["outgoing"], 0)
        future = self.tower.get_trade_control_tower(self.wh.id, "outgoing", self.next_day)
        self.assertEqual(future["transfers"]["late"], 0)
        self.assertEqual(future["stock"]["rows"][0]["on_hand"], 25)
        drill = self.tower.open_trade_control_source("stock", self.product.id, self.wh.id)
        self.assertEqual(drill["res_model"], "stock.quant")
        self.assertEqual(drill["target"], "new")
        self.assertNotIn(self.wh_other.lot_stock_id, self.env["stock.quant"].search(drill["domain"]).location_id)
        receipt = next(x for x in inbound["transfer_rows"] if x["note"] == "G15 incoming local")
        drill = self.tower.open_trade_control_source(receipt["target"], receipt["id"])
        self.assertEqual(drill["context"]["form_view_initial_mode"], "readonly")
        with self.assertRaises(AccessError):
            self.tower.open_trade_control_source("native_transfer", self.foreign_receipt.id)
        with self.assertRaises(AccessError):
            self.tower.get_trade_control_tower(self.wh_other.id)
        with self.assertRaises(UserError):
            self.tower.get_trade_control_tower(end="1900-01-01", start="2000-01-01")
        with self.assertRaises(UserError):
            self.tower.get_trade_control_tower(direction=["incoming"])
        expected = datetime.combine(fields.Date.from_string("2026-12-21"), datetime.min.time())-timedelta(hours=7)
        self.assertEqual(self.tower._tower_dates("2026-12-21", None)[0], expected)

    def test_document_readiness_changes_on_refresh(self):
        base = self.tower.get_trade_control_tower(self.wh.id, "outgoing")
        self.assertGreaterEqual(base["documents"]["not_started"], 1)
        self.assertIn(self.pick.name, [x["ref"] for x in base["alerts"] if x["target"] == "td_shipment"])
        doc = self.env["exim.trade.document"].sudo().create({
            "picking_id": self.pick.id, "kind": "packing", "required_item": True,
            "owner_id": self.ops.id, "due_date": fields.Date.context_today(self.tower)-timedelta(days=1),
        })
        alerts = self.tower.get_trade_control_tower(self.wh.id, "outgoing")
        self.assertEqual(alerts["documents"]["overdue"], base["documents"]["overdue"]+1)
        row = next(r for r in alerts["alerts"] if r["target"] == "td_document" and r["id"] == doc.id)
        self.assertEqual(row["status"], "Overdue checklist item")
        self.assertEqual(self.tower.get_screen(row["target"], row["id"])["ref"], self.pick.name)
        version = self.env["exim.trade.document.version"].sudo().create({
            "document_id": doc.id, "number": 1, "filename": "qa-only.pdf",
            "file_data": base64.b64encode(b"%PDF-1.4 fictional QA-only fixture").decode(),
            "added_by": self.ops.id,
        })
        doc.sudo().current_version_id = version
        pending = self.tower.get_trade_control_tower(self.wh.id, "outgoing")
        self.assertEqual(pending["documents"]["pending"], alerts["documents"]["pending"]+1)
        self.assertEqual(pending["documents"]["missing"], alerts["documents"]["missing"]-1)
        self.assertEqual(pending["documents"]["overdue"], alerts["documents"]["overdue"])
        self.tower.run_step("td_document", doc.id, "td_review")
        reviewed = self.tower.get_trade_control_tower(self.wh.id, "outgoing")
        self.assertEqual(reviewed["documents"]["overdue"], alerts["documents"]["overdue"]-1)
        self.assertEqual(reviewed["documents"]["reviewed"], alerts["documents"]["reviewed"]+1)
        self.assertNotIn(doc.id, [r["id"] for r in reviewed["alerts"] if r["target"] == "td_document"])

    def test_assigned_finance_buyer_review_and_forbidden_roles(self):
        finance = self.model.with_user(self.finance)
        view = finance.get_screen("trade_control_tower")
        self.assertEqual(view["title"], "Trade Control Tower")
        self.assertEqual(view["tower"]["orders"]["quotes"], 1)
        self.assertIn(self.pending.id, [x["id"] for x in view["tower"]["order_rows"] if x["target"] == "approval"])
        self.assertIsNone(view["tower"]["transfers"])
        self.assertIsNone(view["tower"]["stock"])
        self.assertIsNone(view["tower"]["documents"])
        with self.assertRaises(AccessError):
            finance.open_trade_control_source("stock", self.product.id, self.wh.id)
        with self.assertRaises(AccessError):
            finance.with_company(self.other).get_trade_control_tower()
        for user in self.sales | self.unassigned | self.portal:
            w = self.model.with_user(user)
            with self.assertRaises(AccessError):
                w.get_trade_control_tower()
            with self.assertRaises(AccessError):
                w.get_screen("trade_control_tower")
