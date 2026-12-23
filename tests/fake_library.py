"""A stand-in for the MediaAccessibility library, with the same function names."""


class Function:
    def __init__(self, call):
        self._call = call

    def __call__(self, *args):
        return self._call(*args)


class FakeLibrary:
    def __init__(self, ignore_writes=False):
        self.values = {"Type": 4, "Enabled": False, "Red": 0.5, "Green": 0.5, "Blue": 0.5}
        self.calls = []
        self.ignore_writes = ignore_writes
        prefix = "MADisplayFilterPref"
        for name, key in (("Type", "Type"), ("CategoryEnabled", "Enabled")):
            setattr(self, f"{prefix}Get{name}", Function(lambda _c, k=key: self.values[k]))
            setattr(self, f"{prefix}Set{name}", Function(lambda _c, v, k=key: self._set(k, v)))
        for channel in ("Red", "Green", "Blue"):
            tail = f"{channel}ColorCorrectionIntensity"
            get = Function(lambda k=channel: max(0.25, self.values[k]))
            setattr(self, f"{prefix}Get{tail}", get)
            setattr(self, f"{prefix}Set{tail}", Function(lambda v, k=channel: self._set(k, v)))

    def _set(self, key, value):
        self.calls.append((key, value))
        if not self.ignore_writes:
            self.values[key] = value
