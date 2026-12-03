"""Checks of the shadow geometry. Run: python -m pytest -q tests"""
import numpy as np

from src.s05_shadows import geometry_check, shadow_mask


def test_known_shadow_lengths():
    res = geometry_check()
    assert res["ok"], res


def test_lower_neighbour_casts_no_shadow():
    dsm = np.zeros((60, 60), np.float32)
    dsm[20:40, 10:30] = 6.0
    dsm[20:40, 30:50] = 6.2          # only 0.2 m taller: below the 0.3 m tolerance
    assert not shadow_mask(dsm, 90, 20)[20:40, 10:30].any()
