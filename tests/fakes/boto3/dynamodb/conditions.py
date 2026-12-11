class _Cond:
    def __init__(self, name, value): self.name = name; self.value = value
class Key:
    def __init__(self, name): self.name = name
    def eq(self, v): return _Cond(self.name, v)
