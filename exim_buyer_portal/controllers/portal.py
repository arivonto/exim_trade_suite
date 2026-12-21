import re

from odoo import http
from odoo.http import request
from odoo.addons.exim_buyer_portal.models.shares import buyer_only
from odoo.addons.exim_trade_documents.models.trade_documents import UPLOAD_MAX


class EximBuyerPortal(http.Controller):
    @http.route("/exim/buyer", type="http", auth="user", methods=["GET"])
    def buyer_home(self):
        if not buyer_only(request.env.user.sudo()):
            return request.not_found()
        shares = request.env["exim.buyer.case.share"]._visible_to(request.env.user)
        response = request.render("exim_buyer_portal.buyer_home",
                                  {"cases": [share._buyer_projection() for share in shares]})
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    @http.route("/exim/buyer/case/<int:case_id>/file/<int:release_id>",
                type="http", auth="user", methods=["GET"])
    def buyer_file(self, case_id, release_id):
        share = request.env["exim.buyer.case.share"]._visible_to(request.env.user, case_id)
        if not share:
            return request.not_found()
        row = request.env["exim.buyer.document.release"].sudo().search(
            [("id", "=", release_id), ("share_id", "=", share.id)], limit=1)
        if not row or not row._downloadable():
            return request.not_found()
        version = row.version_id.with_context(bin_size=False)
        filename = version.filename or ""
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.()-]{0,110}\.pdf", filename, re.IGNORECASE):
            return request.not_found()
        value = version.file_data
        if not value or value.size > UPLOAD_MAX:
            return request.not_found()
        blob = value.content
        if not blob.startswith(b"%PDF-"):
            return request.not_found()
        return request.make_response(blob, headers=[
            ("Content-Type", "application/pdf"),
            ("Content-Disposition", f'attachment; filename="{filename}"'),
            ("Cache-Control", "private, no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("X-Robots-Tag", "noindex, nofollow"),
        ])
