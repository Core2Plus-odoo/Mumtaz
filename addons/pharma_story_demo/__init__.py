from . import models


def post_init_hook(env):
    env["pharma.story.demo.seed"].seed()
