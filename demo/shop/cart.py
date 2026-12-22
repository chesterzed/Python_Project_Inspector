import json

from .price import total


class Cart:
    def __init__(self):
        self.items = []

    def to_json(self):
        return json.dumps({"items": self.items, "total": total(self.items)})
