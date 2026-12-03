"""Checks of the panel-fit test and the energy rules. Run: python -m pytest -q tests"""
import numpy as np
import pandas as pd

from src.s07_usable_area import fits_panel
from src.s08_energy import energy


def test_panel_fits_in_either_direction():
    lying = np.zeros((20, 20), bool)
    lying[5:7, 2:6] = True            # 2 m x 1 m on the 0.5 m grid
    standing = lying.T.copy()
    assert fits_panel(lying).sum() == 8 and fits_panel(standing).sum() == 8


def test_strip_too_narrow_is_dropped():
    strip = np.zeros((20, 20), bool)
    strip[5:6, 0:20] = True           # 10 m long but only 0.5 m wide
    assert not fits_panel(strip).any()


def test_energy_rules():
    e = energy(pd.Series([5.0, 10.0, 54.0]), pvout=1602.0)
    assert list(e["viable"]) == [False, True, True]
    assert list(e["kwp"].round(2)) == [0.0, 1.0, 5.4]
    assert list(e["panels"]) == [0, 1, 10]            # floor(5.4 kWp / 540 W) = 10 panels
    assert round(e["kwh_yr"].iloc[2]) == round(5.4 * 1602)
