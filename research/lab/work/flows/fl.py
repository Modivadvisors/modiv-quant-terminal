"""Shared helpers for the forced-flow research (researcher `flows`)."""
import os, sys
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import numpy as np, pandas as pd
from pandas.tseries.holiday import (AbstractHolidayCalendar, Holiday, nearest_workday, USMartinLutherKingJr, USPresidentsDay,
                                    GoodFriday, USMemorialDay, USLaborDay, USThanksgivingDay, sunday_to_monday)
from lab import load, neutral, test, gates, simulate, sharpe  # noqa

class NYSE(AbstractHolidayCalendar):
    rules = [Holiday("NY", month=1, day=1, observance=sunday_to_monday), USMartinLutherKingJr, USPresidentsDay, GoodFriday,
             USMemorialDay, Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01", observance=nearest_workday),
             Holiday("July4", month=7, day=4, observance=nearest_workday), USLaborDay, USThanksgivingDay,
             Holiday("Xmas", month=12, day=25, observance=nearest_workday)]

def sessions(start="2015-01-01", end="2028-12-31"):
    """Exchange calendar from the published rules, so 'sessions left in the month' never reads the data's own future."""
    d = pd.bdate_range(start, end)
    return d.difference(NYSE().holidays(start, end))

CAL = sessions()

def cal_frame(idx):
    """For each date: tdom = session number in the month (1..), left = sessions remaining after today in the month."""
    c = pd.DataFrame(index=CAL); k = c.index.to_period("M")
    c["tdom"] = np.arange(len(c)) - pd.Series(np.arange(len(c)), c.index).groupby(k).transform("min").to_numpy() + 1
    c["n"] = pd.Series(1, c.index).groupby(k).transform("sum").to_numpy()
    c["left"] = c["n"] - c["tdom"]
    fr = pd.Series(c.index.where((c.index.weekday == 4)), c.index)
    c["third_fri"] = (c.index.weekday == 4) & (c.index.day >= 15) & (c.index.day <= 21)
    return c.reindex(idx, method="ffill")

def cal_ahead(idx, k):
    """The calendar row of the session k steps after each date in idx (public knowledge)."""
    pos = CAL.searchsorted(idx, side="right") - 1
    return cal_frame(CAL[pos + k]).set_axis(idx)

def blank(d): return pd.DataFrame(0.0, index=d.close.index, columns=d.close.columns)
