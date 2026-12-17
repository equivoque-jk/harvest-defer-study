"""Boundary checks for the A rotation inventory, independent of scheduling."""
import math

import pytest

from identity_inventory import classify


def rotation(t, a=1, label="Z"):
    return {"gate": "PauliEvolution", "parameters": [repr(t)],
            "pauli": [[label, [0], [a, 0]]]}


@pytest.mark.parametrize("t,a,kind,phase,k", [
    (0.0, 1, "zero", 0, 0),
    (-0.0, 1, "zero", 0, 0),
    (math.nextafter(0.0, 1.0), 1, "other", 0, None),
    (math.pi/4, 1, "nonidentity_clifford", 0, 1),
    (-math.pi/4, 2, "nonidentity_clifford", 0, -2),
    (math.nextafter(math.pi/4, 1.0), 1, "other", 0, None),
    (math.pi, 1, "other", 1, 4),
    (-2*math.pi, 1, "other", 1, -8),
])
def test_rotation_classes(t, a, kind, phase, k):
    assert classify(rotation(t, a)) == (kind, phase, a*t, k)


@pytest.mark.parametrize("op", [
    rotation(0, 0), rotation(1, 1, ""), rotation(math.inf), rotation(1, math.nan),
    rotation(1, 1, "I"),
])
def test_invalid_assumptions(op):
    with pytest.raises(ValueError):
        classify(op)
