class _Dummy:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: None


def __getattr__(name):
    if name[:1].isupper():
        return _Dummy
    return lambda *a, **k: None
