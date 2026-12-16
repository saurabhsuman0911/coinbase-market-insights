# Co-authored by Saurabh Suman and GitHub Copilot
# NOTE: This script is only used to SELECT the forecast model (see README,
# "Choosing the forecast model"). The main program (main.py) does not need it.
"""Experiment: compare 3 forecasting models on recorded mid-prices.

Run from the project folder:
    Use the included 20-minute BTC-USD recording:
        python model_selection/compare_models.py
    Or record new data first and compare on that:
        python model_selection/collect_prices.py BTC-USD 20
        python model_selection/compare_models.py /tmp/prices.csv

For each test moment, every model only sees the prices BEFORE that moment
(the last 5 minutes). Its forecast for 60 seconds later is then compared
with the real price 60 seconds later.
"""

import csv
import os
import sys
import time

import numpy as np

# Let Python find metrics.py in the project folder (one level up).
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from metrics import FORECAST_HORIZON, FORECAST_LOOKBACK, forecast_arima, forecast_naive

STEP = 5  # make a test forecast every 5 seconds

# The 20-minute recording used for the results in the README, next to this script.
DEFAULT_DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prices_btc_usd_20min.csv")


def forecast_linear(prices):
    """Straight line (numpy.polyfit) through the prices, extended 60 seconds ahead."""
    x = np.arange(len(prices))  # one price per second, so x = seconds
    slope, intercept = np.polyfit(x, prices, 1)
    return slope * (len(prices) - 1 + FORECAST_HORIZON) + intercept


MODELS = {
    "Naive baseline": forecast_naive,
    "ARIMA(1,1,1)": forecast_arima,
    "NumPy linear (polyfit)": forecast_linear,
}


def main():
    # Use the file given on the command line, or the included recording.
    if len(sys.argv) > 1:
        data_file = sys.argv[1]
    else:
        data_file = DEFAULT_DATA_FILE
    print(f"Reading {data_file}")

    with open(data_file) as file:
        rows = []
        for row in csv.DictReader(file):
            rows.append((int(row["timestamp"]), float(row["mid_price"])))
    price_at = dict(rows)
    print(f"Loaded {len(rows)} prices ({len(rows) / 60:.1f} minutes)")

    errors = {name: [] for name in MODELS}
    seconds_used = {name: 0.0 for name in MODELS}

    for i in range(FORECAST_LOOKBACK, len(rows), STEP):
        now = rows[i][0]
        actual = price_at.get(now + FORECAST_HORIZON)
        if actual is None:
            continue  # no real price 60 seconds later (end of data or a gap)
        prices = []
        for pair in rows[i - FORECAST_LOOKBACK + 1 : i + 1]:  # the 300 rows up to now
            prices.append(pair[1])
        for name, forecast in MODELS.items():
            start = time.time()
            predicted = forecast(prices)
            seconds_used[name] += time.time() - start
            errors[name].append(abs(predicted - actual))

    tests = len(errors["Naive baseline"])
    if tests == 0:
        needed = (FORECAST_LOOKBACK + FORECAST_HORIZON) // 60
        print(f"Not enough data yet: need more than {needed} minutes of prices.")
        return
    naive_error = sum(errors["Naive baseline"]) / tests
    print(f"Test forecasts per model: {tests}\n")
    print(f"{'Model':<24}{'Avg error':>12}{'vs naive':>10}{'ms/forecast':>13}")
    for name in MODELS:
        average = sum(errors[name]) / tests
        change = (average - naive_error) / naive_error * 100
        speed = seconds_used[name] / tests * 1000
        print(f"{name:<24}{average:>12.2f}{change:>+9.1f}%{speed:>13.1f}")


if __name__ == "__main__":
    main()
