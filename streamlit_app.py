# Co-authored by Saurabh Suman and GitHub Copilot
"""A simple web page that shows the same metrics as the command line.

Run from the project folder:
    streamlit run streamlit_app.py                 (BTC-USD)
    streamlit run streamlit_app.py -- ETH-EUR      (another product)

It reuses everything from main.py: the Coinbase listener, the order book
and the metrics. Only the way the numbers are shown is different.
"""

import sys
import threading
import time
from datetime import datetime

import streamlit as st

import main as main_module
from main import fmt
from metrics import average_error, average_mid_price
from order_book import best_ask, best_bid

PRODUCT = sys.argv[1].upper() if len(sys.argv) > 1 else "BTC-USD"


def record_every_second(app):
    """The same 1-second loop as main.py, but without printing."""
    while True:
        time.sleep(1)
        with app.lock:
            app.record_mid_price(time.time())


# Streamlit runs this file again every time the page refreshes.
# @st.cache_resource makes sure the two background threads are started only once,
# and always gives back the same main module, so we read the same book and
# metrics that the threads are updating.
@st.cache_resource
def start_background_work():
    main_module.start_listening(PRODUCT)
    threading.Thread(target=record_every_second, args=(main_module,), daemon=True).start()
    return main_module


main = start_background_work()

st.set_page_config(page_title=f"{PRODUCT} metrics", layout="wide")
st.title(f"{PRODUCT} – live order book metrics")
st.caption("Data: public Coinbase level2 feed. The page refreshes every 5 seconds.")


@st.fragment(run_every=main.PRINT_EVERY_SECONDS)
def show_metrics():
    now = time.time()
    # Read everything while holding the lock, so the numbers belong together.
    averages = []
    arima_errors = []
    naive_errors = []
    with main.lock:
        bid = best_bid(main.book)
        ask = best_ask(main.book)
        biggest_spread = main.metrics["biggest_spread"]
        forecast = main.metrics["arima"]["latest_forecast"]
        for minutes in (1, 5, 15):
            averages.append(fmt(average_mid_price(main.metrics, now, minutes)))
            arima_errors.append(fmt(average_error(main.metrics, "arima", now, minutes)))
            naive_errors.append(fmt(average_error(main.metrics, "naive", now, minutes)))

    st.write(f"Last update: {datetime.now():%H:%M:%S}")

    if bid is None or ask is None:
        st.info("Waiting for order book data ...")
        return

    st.subheader("Best prices")
    col1, col2, col3 = st.columns(3)
    col1.metric("Highest bid", fmt(bid[0]))
    col1.caption(f"Quantity: {fmt(bid[1], 8)}")
    col2.metric("Lowest ask", fmt(ask[0]))
    col2.caption(f"Quantity: {fmt(ask[1], 8)}")
    col3.metric("Biggest bid/ask difference seen so far", fmt(biggest_spread))

    st.subheader("Average mid-price")
    col1, col2, col3 = st.columns(3)
    col1.metric("Last 1 min", averages[0])
    col2.metric("Last 5 min", averages[1])
    col3.metric("Last 15 min", averages[2])

    st.subheader("Forecast")
    st.metric("Forecasted mid-price in 60 seconds (ARIMA)", fmt(forecast))

    st.subheader("Average forecast error on previous 60-second forecasts")
    st.table({
        "Window": ["Last 1 min", "Last 5 min", "Last 15 min"],
        "ARIMA": arima_errors,
        "Naive baseline": naive_errors,
    })


show_metrics()
