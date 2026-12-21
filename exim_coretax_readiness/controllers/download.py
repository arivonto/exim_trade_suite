from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request


class CoretaxHandoff(http.Controller):
    @http.route("/exim/coretax/handoff/<int:ident>", type="http", auth="user", methods=["GET"])
    def handoff(self, ident):
        try:
            body = request.env["exim.coretax.packet"]._download(ident)
        except AccessError:
            return request.not_found()
        return request.make_response(body, headers=[
            ("Content-Type","text/plain; charset=utf-8"),
            ("Content-Disposition",'attachment; filename="exim-berkas-pendukung-pajak.txt"'),
            ("Cache-Control","private, no-store"),("X-Content-Type-Options","nosniff"),
        ])
