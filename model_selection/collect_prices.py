# Co-authored by Saurabh Suman and GitHub Copilot
# NOTE: This script is only used to SELECT the forecast model (see README,
# "Choosing the forecast model"). The main program (main.py) does not need it.
"""Experiment helper: record the live mid-price once per second into /tmp/prices.csv
(outside OneDrive, which can time out on files written every second).

Run from the project folder:
    python model_selection/collect_prices.py BTC-USD 20      (product, minutes)
"""

import csv
import os
import sys
import time

# Let Python find main.py and order_book.py in the project folder (one level up).
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # reuse the order book and WebSocket code from main.py
from order_book import best_ask, best_bid

product = sys.argv[1] if len(sys.argv) > 1 else "BTC-USD"
minutes = int(sys.argv[2]) if len(sys.argv) > 2 else 20

main.start_listening(product)

with open("/tmp/prices.csv", "w", newline="") as file:
    writer = csv.writer(file)
    writer.writerow(["timestamp", "mid_price"])
    end_time = time.time() + minutes * 60
    rows = 0
    while time.time() < end_time:
        time.sleep(1)
        with main.lock:
            bid = best_bid(main.book)
            ask = best_ask(main.book)
        if bid and ask:
            writer.writerow([round(time.time()), (bid[0] + ask[0]) / 2])
            file.flush()
            rows += 1
            if rows % 60 == 0:
                print(f"{rows // 60} minute(s) recorded")

print(f"Done: {rows} rows saved to /tmp/prices.csv")
