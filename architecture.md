# Architecture – Part 1 proof of concept

This describes how the command-line tool (`python main.py BTC-USD`) is built.
For the cloud architecture (Part 2), see the [README](README.md#part-2--cloud-architecture-aws--snowflake--dbt).

## 1. Overview

```mermaid
flowchart TB
    WS[("Coinbase Advanced Trade WebSocket<br/>channels: level2 + heartbeats")]

    subgraph APP["One Python process: main.py (command line) or streamlit_app.py (web page)"]
        direction TB
        subgraph T1["Listener thread (all the time)"]
            LF["listen_forever<br/>connect / reconnect"]
            OM["on_message<br/>sequence check,<br/>apply snapshot + updates"]
        end

        subgraph STATE["Shared state in memory (protected by one lock)"]
            BOOK[("book<br/>bids + asks<br/>order_book.py")]
            MET[("metrics<br/>mid-prices, forecasts, errors<br/>metrics.py")]
        end

        subgraph T2["1-second loop"]
            MID["mid-price =<br/>(best bid + best ask) / 2"]
            FC["add_mid_price<br/>ARIMA + naive forecast,<br/>check 60-second-old forecasts"]
        end

        subgraph OUT["Output (every 5 seconds)"]
            REP["print_report<br/>command line"]
            WEB["show_metrics<br/>Streamlit web page"]
        end
    end

    USER(["Terminal"])
    BROWSER(["Browser<br/>localhost:8501"])

    WS -- "JSON messages" --> OM
    LF --- OM
    OM -- "update_book / clear_book" --> BOOK
    OM -- "observe_spread" --> MET
    BOOK -- "best_bid / best_ask" --> MID
    MID --> FC --> MET
    BOOK --> REP
    MET --> REP
    REP --> USER
    BOOK --> WEB
    MET --> WEB
    WEB --> BROWSER
```

The program is **one process with two threads** that share two in-memory
dictionaries. The same code runs as a command-line tool or as a Streamlit web page;
only the output is different:

| Part | Runs | Job |
|------|------|-----|
| **Listener thread** | All the time | Keeps a live copy of the order book, using every message from Coinbase. |
| **1-second loop** | Every 1 second | Records the mid-price, makes forecasts, checks old forecasts. In `main.py` this is the main thread; in `streamlit_app.py` it is a background thread. |
| **Output** | Every 5 seconds | `print_report` prints to the terminal (`main.py`), or `show_metrics` updates the web page (`streamlit_app.py`). Both read the same shared state. |
| **Lock** | – | Makes sure only one thread at a time reads or changes the shared data. |

## 2. Components

| Component | File | Responsibility |
|-----------|------|----------------|
| Feed connection | `main.py` – `listen_forever`, `on_open`, `on_error` | Connect to Coinbase, subscribe to `level2` and `heartbeats`, reconnect after 3 s if the connection drops. |
| Message handler | `main.py` – `on_message` | Check sequence numbers, apply snapshot and update events to the book, track the biggest spread. |
| Order book | `order_book.py` | Store `price → quantity` for bids and asks; find the highest bid and lowest ask. |
| Metrics engine | `metrics.py` | Keep 15 minutes of mid-prices; forecast with ARIMA(1,1,1) and a naive baseline; measure forecast errors; calculate the 1/5/15-minute averages. |
| Report | `main.py` – `print_report`, `main`, `record_mid_price` | Run the 1-second loop and print the five required insights every 5 seconds. |
| Web page (optional) | `streamlit_app.py` | Starts the same listener and 1-second loop in the background and shows the five insights in a browser, refreshed every 5 seconds. |
| Model selection (offline) | `model_selection/` | Record mid-prices to CSV and compare forecast models. Not used by the running tool. |

## 3. Data flow

```mermaid
sequenceDiagram
    participant CB as Coinbase
    participant L as Listener thread
    participant S as Shared state (book, metrics)
    participant M as 1-second loop
    participant U as Terminal (main.py)
    participant W as Web page (streamlit_app.py)

    L->>CB: subscribe level2 + heartbeats (BTC-USD)
    CB-->>L: snapshot (whole order book)
    L->>S: clear_book, then update_book for every level
    loop many times per second
        CB-->>L: update (changed price levels)
        L->>S: update_book, observe_spread
    end
    loop every 1 second
        M->>S: record_mid_price → best bid/ask, mid-price
        M->>S: add_mid_price → forecasts, errors
    end
    alt command line (main.py)
        loop every 5 seconds
            S-->>U: print_report
        end
    else web page (streamlit_app.py)
        loop every 5 seconds
            S-->>W: show_metrics
        end
    end
```

## 4. Data held in memory

| Data | Shape | How much is kept |
|------|-------|------------------|
| `book["bids"]`, `book["asks"]` | `{price: quantity}` | The whole live order book (roughly 10,000 bids and 27,000 asks for BTC-USD). |
| `metrics["mid_prices"]` | list of `(time, mid_price)` | Last 15 minutes, one per second (≈ 900 items). |
| `metrics["arima"]["pending"]`, `metrics["naive"]["pending"]` | list of `(time_it_is_for, forecast)` | Forecasts waiting to be checked (≈ 60 each). |
| `metrics["arima"]["errors"]`, `metrics["naive"]["errors"]` | list of `(time_checked, error)` | Last 15 minutes (≈ 900 each). |
| `metrics["biggest_spread"]` | one number | Since start. |

Everything is in memory. Nothing is saved when the program stops.

## 5. Reliability: what happens when things go wrong

```mermaid
flowchart TD
    A[Message arrives] --> B{sequence_num =<br/>last + 1?}
    B -- yes --> C[Apply to book]
    B -- "no: a message was lost" --> D[Close connection]
    E[Connection drops<br/>or is closed] --> F[clear_book:<br/>empty the book]
    D --> F
    F --> G[Main loop sees empty book:<br/>records nothing,<br/>report shows 'Waiting ...']
    G --> H[Wait 3 s, reconnect]
    H --> I[Fresh snapshot<br/>refills the book]
    I --> C
```

| Situation | What the program does |
|-----------|-----------------------|
| A message is lost (sequence number skipped) | Closes the connection. The reconnect sends a fresh snapshot, so the book is correct again. |
| The connection drops | Empties the book, so no out-of-date prices are recorded; reconnects after 3 seconds. |
| A quiet market | `heartbeats` keeps the connection alive; pings every 20 s detect a dead connection. |
| ARIMA cannot fit the data | Returns no forecast for that second; the program continues. |
| Company network with a TLS-inspecting proxy | `truststore` uses the operating system's certificates. |

## 6. Main design choices

| Choice | Why |
|--------|-----|
| Advanced Trade `level2` feed | Public (no API key), full order book, and sequence numbers to detect lost data. See [Choosing the data feed](README.md#choosing-the-data-feed). |
| Two threads and one lock | Simple way to receive messages continuously while calculating on a fixed 1-second schedule. |
| One mid-price sample per second | Makes the 1/5/15-minute averages time-weighted and gives the forecast model evenly spaced data. |
| ARIMA(1,1,1) plus a naive baseline | ARIMA was best in a 20-minute live comparison; the naive error is shown next to it so it is clear whether ARIMA adds value. See [Choosing the forecast model](README.md#choosing-the-forecast-model). |
| Plain dictionaries and functions | Easy to read and explain; enough for a proof of concept. |

## 7. Known limitations

- **One product per run.** Start the program again to watch another product.
- **ARIMA runs while the lock is held** (about 10 ms per second). The listener
  waits during that time; messages are delayed, not lost.
- **`max()` / `min()` scan the whole book** to find the best prices. Fast
  enough here; a production system would use a sorted structure.
- **In memory only.** History and the biggest spread are lost when the
  program stops. Part 2 covers storing the feed durably.
- **Prices are `float`s**, as in the challenge schema. Production code would
  use `Decimal`.
