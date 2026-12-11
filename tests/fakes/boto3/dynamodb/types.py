class TypeDeserializer:
    def deserialize(self, v):
        (t, val), = v.items()
        if t == "S": return val
        if t == "BOOL": return val
        if t == "N": return int(val)
        if t == "L": return [self.deserialize(x) for x in val]
        if t == "M": return {k: self.deserialize(x) for k, x in val.items()}
        if t == "NULL": return None
        raise ValueError(t)
