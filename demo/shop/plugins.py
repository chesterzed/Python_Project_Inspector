from importlib import import_module

import shop.missing
from ... import settings


def load_plugin(name):
    return import_module(name)
