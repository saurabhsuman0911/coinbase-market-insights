# Co-authored by Saurabh Suman and GitHub Copilot
"""Keeps the history we need and calculates the metrics.

All the data is kept in one plain dictionary (see new_metrics below).
All times are plain numbers of seconds (like time.time()).
"""

import warnings

from statsmodels.tsa.arima.model import ARIMA

FORECAST_HORIZON = 60        # predict the mid-price 60 seconds ahead
FORECAST_LOOKBACK = 300      # models use the last 5 minutes of mid-prices (1 per second)
MIN_POINTS_TO_FORECAST = 30  # need at least 30 seconds of data before we forecast
KEEP_HISTORY = 15 * 60       # we never need more than 15 minutes of history


def new_metrics():
    """Everything the program remembers, in one dictionary."""
    return {
        "biggest_spread": None,
        "mid_prices": [],   # list of (time, mid_price)
        "arima": {"latest_forecast": None, "pending": [], "errors": []},
        "naive": {"latest_forecast": None, "pending": [], "errors": []},
    }
    # "latest_forecast" = the newest forecast
    # "pending"         = list of (time_it_is_for, forecast), not checked yet
    # "errors"          = list of (time_checked, error)


def keep_recent(history, now, seconds):
    """Return only the (time, value) pairs from the last `seconds` seconds."""
    start_time = now - seconds
    recent = []
    for pair in history:
        timestamp = pair[0]
        if timestamp >= start_time:
            recent.append(pair)
    return recent


def average_since(history, now, seconds):
    """Average of the values from the last `seconds` seconds, or None if there are none."""
    recent = keep_recent(history, now, seconds)
    if len(recent) == 0:
        return None

    total = 0
    for pair in recent:
        value = pair[1]
        total = total + value
    return total / len(recent)


def forecast_naive(prices):
    """Baseline: the price in 60 seconds will be the same as the price now."""
    last_price = prices[-1]
    return last_price


def forecast_arima(prices):
    """ARIMA(1,1,1) from the statsmodels library.

    prices are sampled once per second, so 60 steps ahead = 60 seconds ahead.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # ARIMA prints many harmless warnings
        try:
            model = ARIMA(prices, order=(1, 1, 1))
            fitted_model = model.fit()
            next_60_prices = fitted_model.forecast(steps=FORECAST_HORIZON)
            price_in_60_seconds = next_60_prices[-1]
            return float(price_in_60_seconds)
        except Exception:
            return None  # e.g. the model could not be fitted on this data


def check_and_forecast(record, forecast, now, mid_price):
    """Called every second for one model.

    record   = the model's dictionary (metrics["arima"] or metrics["naive"])
    forecast = the forecast made now (or None)
    """
    # 1) Check old forecasts whose 60 seconds are over.
    still_waiting = []
    for pair in record["pending"]:
        time_it_is_for = pair[0]
        predicted = pair[1]
        if time_it_is_for <= now:
            error = abs(predicted - mid_price)
            record["errors"].append((now, error))
        else:
            still_waiting.append(pair)
    record["pending"] = still_waiting

    # 2) Store the new forecast, to be checked 60 seconds from now.
    record["latest_forecast"] = forecast
    if forecast is not None:
        record["pending"].append((now + FORECAST_HORIZON, forecast))

    # 3) Throw away errors older than 15 minutes (we never use them).
    record["errors"] = keep_recent(record["errors"], now, KEEP_HISTORY)


def observe_spread(metrics, highest_bid, lowest_ask):
    """Remember the biggest (ask - bid) gap we have ever seen."""
    spread = lowest_ask - highest_bid
    if metrics["biggest_spread"] is None:
        metrics["biggest_spread"] = spread
    elif spread > metrics["biggest_spread"]:
        metrics["biggest_spread"] = spread


def add_mid_price(metrics, now, mid_price):
    """Called once per second with the current mid-price."""
    # 1) Save the new mid-price and throw away data older than 15 minutes.
    metrics["mid_prices"].append((now, mid_price))
    metrics["mid_prices"] = keep_recent(metrics["mid_prices"], now, KEEP_HISTORY)

    # 2) Make a plain list of the prices from the last 5 minutes.
    prices = []
    for pair in metrics["mid_prices"]:
        timestamp = pair[0]
        price = pair[1]
        if timestamp > now - FORECAST_LOOKBACK:
            prices.append(price)

    # 3) Forecast, if we have enough prices.
    arima_forecast = None
    naive_forecast = None
    if len(prices) >= MIN_POINTS_TO_FORECAST:
        arima_forecast = forecast_arima(prices)
        naive_forecast = forecast_naive(prices)

    # 4) Check old forecasts and store the new ones.
    check_and_forecast(metrics["arima"], arima_forecast, now, mid_price)
    check_and_forecast(metrics["naive"], naive_forecast, now, mid_price)


def average_mid_price(metrics, now, minutes):
    return average_since(metrics["mid_prices"], now, minutes * 60)


def average_error(metrics, model, now, minutes):
    """model is "arima" or "naive"."""
    return average_since(metrics[model]["errors"], now, minutes * 60)
