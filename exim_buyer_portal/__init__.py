from . import models, controllers


def post_init_hook(env):
    # The external ID is visible only after groups.xml finished loading.
    env["res.groups"]._apply_group_regular()
