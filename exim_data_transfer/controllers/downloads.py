from odoo import http
from odoo.http import request
from odoo.exceptions import AccessError, ValidationError


class EximDownload(http.Controller):
    @http.route("/exim/data-transfer/<string:key>", auth="user", type="http", methods=["GET"])
    def transfer(self, key):
        try:
            data = request.env["exim.workspace.ui"]._transfer_csv(key)
        except AccessError:
            return request.not_found()
        except ValidationError as exc:
            return request.make_response(str(exc), headers=[("Content-Type","text/plain; charset=utf-8"),
                ("Cache-Control","private, no-store")], status=400)
        return request.make_response(data, headers=[
            ("Content-Type","text/csv; charset=utf-8"),
            ("Content-Disposition",f'attachment; filename="exim-{key}.csv"'),
            ("X-Content-Type-Options","nosniff"),("Cache-Control","private, no-store")])
