"""Minimal test runner for environments without pytest installed.

`python -m pytest tests` is the supported way to run the suite. This shim
exists so the tests can also be executed with nothing but NumPy, SciPy and
pandas available -- useful on a locked-down lab machine.
"""
import os
import sys
import traceback
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

if "pytest" not in sys.modules:
    stub = types.ModuleType("pytest")

    class _Raises:
        def __init__(self, exc, match=None):
            self.exc, self.match = exc, match
        def __enter__(self):
            return self
        def __exit__(self, t, v, tb):
            assert t is not None, "expected %s, nothing raised" % self.exc
            assert issubclass(t, self.exc), "expected %s, got %s" % (self.exc, t)
            if self.match:
                assert self.match in str(v), "%r not in %r" % (self.match, str(v))
            return True

    class _Approx:
        def __init__(self, value, rel=1e-6, abs=1e-12):
            self.value, self.rel, self.abs = value, rel, abs
        def __eq__(self, other):
            return abs(other - self.value) <= self.abs + self.rel * abs(self.value)

    def _parametrize(argnames, argvalues):
        def deco(fn):
            fn._params = (argnames, argvalues)
            return fn
        return deco

    stub.raises = _Raises
    stub.approx = _Approx
    stub.mark = types.SimpleNamespace(parametrize=_parametrize)
    sys.modules["pytest"] = stub


def run():
    import importlib
    passed = failed = 0
    failures = []
    here = os.path.dirname(os.path.abspath(__file__))
    for filename in sorted(os.listdir(here)):
        if not (filename.startswith("test_") and filename.endswith(".py")):
            continue
        module = importlib.import_module("tests." + filename[:-3])

        # unittest.TestCase classes, collected without importing pytest.
        import unittest as _unittest
        for name in sorted(dir(module)):
            obj = getattr(module, name)
            if not (isinstance(obj, type) and issubclass(obj, _unittest.TestCase)):
                continue
            suite = _unittest.defaultTestLoader.loadTestsFromTestCase(obj)
            result = _unittest.TestResult()
            suite.run(result)
            passed += result.testsRun - len(result.failures) - len(result.errors)
            failed += len(result.failures) + len(result.errors)
            for case, tb in result.failures + result.errors:
                failures.append(("%s::%s" % (filename, case), tb))

        # Plain module-level test functions.
        for name in sorted(dir(module)):
            if not name.startswith("test_"):
                continue
            fn = getattr(module, name)
            if isinstance(fn, type):
                continue
            cases = [()]
            if hasattr(fn, "_params"):
                _, values = fn._params
                cases = [(v,) for v in values]
            for case in cases:
                label = "%s::%s%s" % (filename, name,
                                      "[%s]" % (case[0],) if case else "")
                try:
                    fn(*case)
                    passed += 1
                except Exception:
                    failed += 1
                    failures.append((label, traceback.format_exc()))
    for label, tb in failures:
        print("FAILED %s\n%s" % (label, tb))
    print("%d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run())
