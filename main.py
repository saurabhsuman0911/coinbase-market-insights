# Co-authored by Saurabh Suman and GitHub Copilot
"""Coinbase order book metrics - proof of concept.

Run:   python main.py BTC-USD

How it works:
  * A background thread listens to the public Coinbase "level2" WebSocket feed
    and keeps the order book up to date.
  * The main thread wakes up every second, records the mid-price and updates
    the forecasts (ARIMA, plus a naive baseline to compare against).
    Every 5 seconds it prints the metrics.
"""

import argparse
import json
import ssl
import threading
import time
from datetime import datetime

import truststore
import websocket

from metrics import (
    add_mid_price,
    average_error,
    average_mid_price,
    new_metrics,
    observe_spread,
)
from order_book import best_ask, best_bid, clear_book, new_book, update_book

FEED_URL = "wss://advanced-trade-ws.coinbase.com"
PRINT_EVERY_SECONDS = 5

# Shared between the WebSocket thread and the main thread.
# The lock makes sure only one thread uses them at a time.
book = new_book()
metrics = new_metrics()
lock = threading.Lock()
product = "BTC-USD"
last_sequence = None


def on_open(ws):
    global last_sequence
    last_sequence = None
    # level2 = order book snapshot + updates. heartbeats keeps the connection alive.
    ws.send(json.dumps({"type": "subscribe", "channel": "level2", "product_ids": [product]}))
    ws.send(json.dumps({"type": "subscribe", "channel": "heartbeats", "product_ids": [product]}))
    print(f"Connected. Subscribed to {product} ...")


def on_message(ws, raw_message):
    global last_sequence
    message = json.loads(raw_message)

    # Every message has a sequence number. If one is missing we lost data,
    # so we close the connection; the reconnect gives us a fresh snapshot.
    sequence = message.get("sequence_num")
    if last_sequence is not None and sequence is not None and sequence != last_sequence + 1:
        print(f"Missed messages (sequence {last_sequence} -> {sequence}), reconnecting ...")
        ws.close()
        return
    last_sequence = sequence

    if message.get("type") == "error":
        print("Error from Coinbase:", message.get("message"))
        return

    if message.get("channel") != "l2_data":
        return

    with lock:
        for event in message.get("events", []):
            if event.get("type") == "snapshot":
                clear_book(book)
            for change in event.get("updates", []):
                update_book(book, change["side"], change["price_level"], change["new_quantity"])

        bid = best_bid(book)
        ask = best_ask(book)
        if bid and ask:
            observe_spread(metrics, bid[0], ask[0])


def on_error(ws, error):
    print("WebSocket error:", error)


def listen_forever():
    """Connect to Coinbase and reconnect automatically if the connection drops."""
    # truststore = use the operating system's certificates (works behind company proxies).
    ssl_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    while True:
        ws = websocket.WebSocketApp(
            FEED_URL, on_open=on_open, on_message=on_message, on_error=on_error
        )
        ws.run_forever(sslopt={"context": ssl_context}, ping_interval=20, ping_timeout=10)
        # The connection is closed, so the book is out of date: empty it.
        # Nothing is recorded until the new connection sends a fresh snapshot.
        with lock:
            clear_book(book)
        print("Connection closed, reconnecting in 3 seconds ...")
        time.sleep(3)


def fmt(value, decimals=2):
    """Format a number nicely, or show 'n/a' if we do not have it yet."""
    if value is None:
        return "n/a (not enough data yet)"
    return f"{value:,.{decimals}f}"


def print_report(now):
    bid = best_bid(book)
    ask = best_ask(book)
    print()
    print(f"===== {product} at {datetime.now():%H:%M:%S} =====")
    if bid is None or ask is None:
        print("Waiting for order book data ...")
        return
    print(f"Highest bid : {fmt(bid[0])}  (quantity {fmt(bid[1], 8)})")
    print(f"Lowest ask  : {fmt(ask[0])}  (quantity {fmt(ask[1], 8)})")
    print(f"Biggest bid/ask difference seen so far: {fmt(metrics['biggest_spread'])}")
    # Not required by the challenge. Remove the "#" below to also show the current spread.
    # print(f"Current bid/ask difference: {fmt(ask[0] - bid[0])}")
    for minutes in (1, 5, 15):
        print(f"Average mid-price, last {minutes:>2} min: {fmt(average_mid_price(metrics, now, minutes))}")
    print(f"Forecasted mid-price in 60 seconds (ARIMA): {fmt(metrics['arima']['latest_forecast'])}")
    print("Average forecast error on previous 60-second forecasts:")
    for minutes in (1, 5, 15):
        arima_error = fmt(average_error(metrics, "arima", now, minutes))
        naive_error = fmt(average_error(metrics, "naive", now, minutes))
        print(f"  last {minutes:>2} min:  ARIMA {arima_error}   |   naive baseline {naive_error}")


def start_listening(product_name):
    """Start listen_forever in a background thread."""
    global product
    product = product_name.upper()
    # daemon=True means the thread stops when the main program stops.
    threading.Thread(target=listen_forever, daemon=True).start()


def record_mid_price(now):
    """The work done every second: work out the mid-price and update the metrics.

    Must be called while holding the lock. Used by main() and by streamlit_app.py.
    """
    bid = best_bid(book)
    ask = best_ask(book)
    if bid and ask:
        mid_price = (bid[0] + ask[0]) / 2
        add_mid_price(metrics, now, mid_price)


def main():
    parser = argparse.ArgumentParser(description="Live metrics for a Coinbase product.")
    parser.add_argument("product", nargs="?", default="BTC-USD", help="e.g. BTC-USD or ETH-EUR")
    start_listening(parser.parse_args().product)

    seconds = 0
    try:
        while True:
            time.sleep(1)
            seconds += 1
            now = time.time()
            with lock:
                record_mid_price(now)
                if seconds % PRINT_EVERY_SECONDS == 0:
                    print_report(now)
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
