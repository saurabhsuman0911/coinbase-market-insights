# Co-authored by Saurabh Suman and GitHub Copilot
from metrics import (
    add_mid_price,
    average_error,
    average_since,
    forecast_arima,
    new_metrics,
    observe_spread,
)
from order_book import best_ask, best_bid, new_book, update_book


def test_order_book_best_prices_and_removal():
    book = new_book()
    update_book(book, "bid", "100", "1.5")
    update_book(book, "bid", "101", "2")
    update_book(book, "offer", "103", "0.5")
    update_book(book, "ask", "102", "3")
    assert best_bid(book) == (101.0, 2.0)
    assert best_ask(book) == (102.0, 3.0)

    update_book(book, "bid", "101", "0")  # quantity 0 removes the level
    assert best_bid(book) == (100.0, 1.5)


def test_average_only_uses_values_inside_window():
    history = [(0, 10.0), (50, 20.0), (100, 30.0)]
    assert average_since(history, now=100, seconds=60) == 25.0
    assert average_since(history, now=1000, seconds=60) is None


def test_arima_forecast_stays_close_to_a_flat_price():
    prices = [100.0, 100.1] * 30  # 60 prices that wiggle around 100
    assert abs(forecast_arima(prices) - 100.05) < 1


def test_forecast_error_is_measured_when_prediction_is_due():
    metrics = new_metrics()
    for t in range(30):
        add_mid_price(metrics, t, 100.0)  # flat price -> naive forecast is 100
    assert metrics["naive"]["latest_forecast"] == 100.0
    assert metrics["arima"]["errors"] == []  # no forecast is 60 seconds old yet
    add_mid_price(metrics, 29 + 60, 105.0)  # 60 s later the real price is 105
    assert metrics["naive"]["errors"][0][1] == 5.0
    assert average_error(metrics, "naive", now=89, minutes=1) == 5.0
    assert len(metrics["arima"]["errors"]) == 1


def test_biggest_spread_is_remembered():
    metrics = new_metrics()
    observe_spread(metrics, 100, 103)
    observe_spread(metrics, 100, 101)
    assert metrics["biggest_spread"] == 3
