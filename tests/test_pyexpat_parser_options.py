import sys
from xml.parsers import expat


p = expat.ParserCreate()
try:
    p.__setattr__(range(2), 0)
except TypeError as exc:
    assert str(exc) == "attribute name must be string, not 'range'"
else:
    raise AssertionError("expected TypeError for a non-string name")

supported = expat.version_info >= (2, 6, 0)
assert p.GetReparseDeferralEnabled() is supported

for enabled in (False, True):
    p = expat.ParserCreate()
    assert p.SetReparseDeferralEnabled([1] if enabled else []) is None
    effective = enabled and supported
    assert p.GetReparseDeferralEnabled() is effective

    starts = []
    p.StartElementHandler = lambda name, attrs: starts.append(name)
    p.Parse(b"<doc", False)
    p.Parse(b"/>", False)
    assert starts == ([] if effective else ["doc"])
    p.Parse(b"", True)
    assert starts == ["doc"]

# The methods depend on the linked Expat. Exercise the same limits
# on the current reference and on every supported bpython build.
if sys.implementation.name != "cpython" or sys.version_info >= (3, 12, 16):
    for prefix, minimum in (
        ("SetBillionLaughsAttackProtection", (2, 4, 0)),
        ("SetAllocTracker", (2, 7, 2)),
    ):
        root = expat.ParserCreate()
        if expat.version_info < minimum:
            assert not hasattr(root, prefix + "ActivationThreshold")
            continue
        set_limit = getattr(root, prefix + "ActivationThreshold")
        assert set_limit(0) is None
        assert set_limit(2**64 - 1) is None
        for value, error in ((-1, ValueError), (2**64, OverflowError),
                             (1.0, TypeError)):
            try:
                set_limit(value)
            except error:
                pass
            else:
                raise AssertionError(value)
        set_factor = getattr(root, prefix + "MaximumAmplification")
        assert set_factor(1.0) is None
        try:
            set_factor(float("nan"))
        except expat.ExpatError as exc:
            assert (exc.code, exc.lineno, exc.offset) == (41, 1, 0)
        else:
            raise AssertionError("accepted NaN")

print("pyexpat parser options OK")
