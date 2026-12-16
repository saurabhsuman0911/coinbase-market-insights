# How the program works

This is a simple guide to the code. The code uses only **variables, lists,
dictionaries, functions, loops and `if`**. There are no classes.

## 1. The idea in one picture

The program does **two things at the same time**:

```mermaid
flowchart LR
    CB[(Coinbase)] -- "messages about<br/>price changes" --> A

    A["Job 1: listen<br/>(runs all the time)<br/>updates the order book"]
    B["Job 2: calculate<br/>(every 1 second)<br/>mid-price + forecasts<br/>shows the report every 5 seconds"]

    A --> BOOK[(book<br/>and<br/>metrics)]
    BOOK --> B
    B --> SCREEN([Report in the terminal<br/>main.py])
    BOOK --> WEB([Web page<br/>streamlit_app.py])
```

- **Job 1** listens to Coinbase and keeps the order book up to date.
- **Job 2** wakes up every second, works out the numbers and prints them every
  5 seconds.

Both jobs use the same two dictionaries, `book` and `metrics`.

The numbers can be shown in two ways: printed in the terminal by `main.py`,
or on a web page by `streamlit_app.py`. Both use the same two jobs; only the
display is different.

## 2. The three main files

| File | What it contains |
|------|------------------|
| [order_book.py](order_book.py) | Functions to store prices and find the best bid and ask. |
| [metrics.py](metrics.py) | Functions for averages, forecasts and forecast errors. |
| [main.py](main.py) | Connects to Coinbase and prints the report. **The program starts here.** |

There is also [streamlit_app.py](streamlit_app.py), an optional web page that
shows the same numbers. It reuses `main.py` and only changes how the numbers
are displayed.

## 3. The data: two dictionaries

### `book` – the order book

```python
book = {
    "bids": {45311.39: 1.12, 45310.00: 0.50},   # price: quantity  (buyers)
    "asks": {45311.40: 0.23, 45312.00: 0.40},   # price: quantity  (sellers)
}
```

- **Highest bid** = the biggest price in `bids` → `max(book["bids"])` → 45311.39
- **Lowest ask** = the smallest price in `asks` → `min(book["asks"])` → 45311.40
- **Mid-price** = `(45311.39 + 45311.40) / 2` = 45311.395
- **Spread** = `45311.40 - 45311.39` = 0.01

### `metrics` – everything we remember

```python
metrics = {
    "biggest_spread": 7.69,
    "mid_prices": [(1000, 45311.39), (1001, 45311.80), ...],   # (time, mid-price), last 15 min
    "arima": {
        "latest_forecast": 45312.35,
        "pending": [(1060, 45312.35), ...],   # (time it is for, forecast) – not checked yet
        "errors":  [(1000, 12.10), ...],      # (time checked, error)
    },
    "naive": { ... same three keys ... },
}
```

Times are seconds, from `time.time()`.

## 4. order_book.py

| Function | What it does |
|----------|--------------|
| `new_book()` | Returns an empty book: `{"bids": {}, "asks": {}}`. |
| `clear_book(book)` | Empties the book. Used when Coinbase sends a full new copy (a "snapshot"). |
| `update_book(book, side, price, quantity)` | Sets `quantity` at `price`. If the quantity is `0`, the price is removed. |
| `best_bid(book)` | Returns `(price, quantity)` of the highest bid, or `None` if empty. |
| `best_ask(book)` | Returns `(price, quantity)` of the lowest ask, or `None` if empty. |

The heart of `update_book`:

```python
if quantity == 0:
    levels.pop(price_level, None)     # nobody wants to trade at this price any more
else:
    levels[price_level] = quantity    # add the price, or change its quantity
```

## 5. main.py

### Starting

```python
python main.py BTC-USD
```

1. `main()` reads `BTC-USD` from the command line.
2. `start_listening()` starts **Job 1** (`listen_forever`) in the background.
3. `main()` itself then runs **Job 2**: a loop that runs every second.

### Job 1: listening to Coinbase

| Function | When it runs | What it does |
|----------|--------------|--------------|
| `listen_forever()` | Once, at start | Connects to Coinbase. If the connection breaks, empties the order book (so no old prices are used), waits 3 seconds and connects again. |
| `on_open(ws)` | When connected | Tells Coinbase: "send me the order book (`level2`) for BTC-USD". |
| `on_message(ws, raw_message)` | **Every message** from Coinbase | Updates the order book (see below). |
| `on_error(ws, error)` | On a connection error | Prints the error. |

We don't call `on_open`, `on_message` and `on_error` ourselves. We give them
to the `websocket` library, and **the library calls them** when something
happens.

**What a Coinbase message looks like** (shortened):

```json
{
  "channel": "l2_data",
  "sequence_num": 42,
  "events": [
    {"type": "update",
     "updates": [
        {"side": "bid",   "price_level": "45311.39", "new_quantity": "1.12"},
        {"side": "offer", "price_level": "45312.00", "new_quantity": "0"}
     ]}
  ]
}
```

**What `on_message` does with it:**

1. Turns the text into a dictionary with `json.loads`.
2. Checks the message number (`sequence_num`). If a number was skipped, a
   message was lost, so it disconnects. The reconnect sends a fresh full copy
   of the book, so it is correct again.
3. Ignores messages that are not order book data (`channel` is not `l2_data`).
4. For each change, calls `update_book(book, side, price_level, new_quantity)`.
   If the event type is `"snapshot"` (a full copy), it calls `clear_book`
   first.
5. Calls `observe_spread` to remember the biggest gap between bid and ask.

### Job 2: the loop in `main()`

```python
while True:
    time.sleep(1)                                 # wait 1 second
    seconds += 1
    now = time.time()
    with lock:
        record_mid_price(now)                     # mid-price + forecasts (see below)
        if seconds % 5 == 0:                      # every 5th second
            print_report(now)
```

`record_mid_price` does the "every second" work. It's a separate function so
the Streamlit page can reuse it:

```python
def record_mid_price(now):
    bid = best_bid(book)
    ask = best_ask(book)
    if bid and ask:
        mid_price = (bid[0] + ask[0]) / 2         # [0] = price, [1] = quantity
        add_mid_price(metrics, now, mid_price)
```

`print_report` prints one line for each question in the challenge.

### What is the `lock`?

Job 1 and Job 2 run at the same time and use the same `book`. Without care,
Job 2 could read the book while Job 1 is halfway through changing it.

`with lock:` means: **"only one job at a time inside this block"**. If the
other job is inside its own `with lock:` block, this job waits until it is
finished.

## 6. metrics.py

| Function | Called | What it does |
|----------|--------|--------------|
| `new_metrics()` | At start | Returns the empty `metrics` dictionary. |
| `observe_spread(metrics, bid, ask)` | After every Coinbase message | If `ask - bid` is bigger than `biggest_spread`, saves it. |
| `add_mid_price(metrics, now, mid_price)` | Every second | Saves the mid-price, deletes data older than 15 minutes, makes the forecasts and checks old forecasts. |
| `forecast_arima(prices)` | Inside `add_mid_price` | Forecasts the price in 60 seconds with ARIMA (from the `statsmodels` library). |
| `forecast_naive(prices)` | Inside `add_mid_price` | "Price in 60 seconds = price now". Used to check whether ARIMA is any better. |
| `check_and_forecast(record, forecast, now, mid_price)` | Inside `add_mid_price` | Checks old forecasts and stores the new one (see below). |
| `keep_recent(history, now, seconds)` | Used by several functions | Returns only the `(time, value)` pairs from the last `seconds` seconds. |
| `average_since(history, now, seconds)` | Used by the two functions below | Average of the values from the last `seconds` seconds. |
| `average_mid_price(metrics, now, minutes)` | By the report | Average mid-price in the last 1, 5 or 15 minutes. |
| `average_error(metrics, model, now, minutes)` | By the report | Average forecast error of `"arima"` or `"naive"`. |

### How a forecast and its error work

A forecast is made **now** for **60 seconds later**. It goes into the
`pending` list and waits. When its time comes, it is compared with the real
price, and the difference goes into the `errors` list.

| Time | What happens |
|-----:|--------------|
| second 100 | Price is 45,300. ARIMA forecasts **45,301.50** for second 160. Saved in `pending` as `(160, 45301.50)`. |
| seconds 101–159 | The forecast waits. |
| second 160 | The real price is **45,310**. Error = `abs(45301.50 - 45310)` = **8.50**. Saved in `errors` as `(160, 8.50)`. |
| second 165 | The report shows the average of all errors from the last 1, 5 and 15 minutes. |

### What ARIMA(1,1,1) means, in simple words

ARIMA looks at how the price **changed** each second. It guesses the next
change from the last change and from its own last mistake, and repeats that
60 times to reach 60 seconds ahead. We don't write this maths ourselves. The
`statsmodels` library does it:

```python
model = ARIMA(prices, order=(1, 1, 1)).fit()
return float(model.forecast(steps=60)[-1])   # [-1] = the last step = 60 seconds ahead
```

## 7. Which code answers which question?

| Challenge question | Code |
|--------------------|------|
| Highest bid and lowest ask, with quantities | `best_bid(book)`, `best_ask(book)` |
| Biggest difference between highest bid and lowest ask so far | `observe_spread` → `metrics["biggest_spread"]` |
| Average mid-price in the last 1, 5 and 15 minutes | `average_mid_price(metrics, now, minutes)` |
| Forecasted mid-price in 60 seconds | `forecast_arima` → `metrics["arima"]["latest_forecast"]` |
| Average forecasting error in the last 1, 5 and 15 minutes | `check_and_forecast` → `average_error(metrics, "arima", now, minutes)` |

## 8. Small Python things you will see

| Code | Meaning |
|------|---------|
| `d.get("events", [])` | Get the value for `"events"`. If it is missing, use `[]` instead of crashing. |
| `pair[0]`, `pair[1]` | A pair `(time, value)`: `[0]` is the time, `[1]` is the value. |
| `bid[0]`, `bid[1]` | `bid` is a pair `(price, quantity)`. `[0]` is the price, `[1]` the quantity. |
| `None` | "No value yet". The report shows it as `n/a`. |
| `global last_sequence` | Lets a function change a variable defined at the top of the file. |
| `threading.Thread(target=listen_forever, daemon=True).start()` | Run `listen_forever` in the background. `daemon=True` = stop it when the program stops. |
| `try: ... except KeyboardInterrupt:` | When you press `Ctrl+C`, print "Stopped." instead of an error. |
| `if __name__ == "__main__": main()` | Run `main()` only when you start this file directly, not when another file imports it. |
