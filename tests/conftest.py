"""KEY_VALUE が未インストールでもテストできるよう、インメモリ代替を差し込む。"""
import sys
import types

try:
    import KEY_VALUE  # noqa: F401
except ImportError:
    class _FakeKVStore:
        def __init__(self, path: str):
            self.path = path
            self.data: dict = {}

        def set(self, key, value):
            self.data[key] = value

        def get_all_query(self):
            return list(self.data.keys())

        def close(self):
            pass

    _mod = types.ModuleType("KEY_VALUE")
    _mod.KVStore = _FakeKVStore
    sys.modules["KEY_VALUE"] = _mod
