# Coinbase Market Data Challenge

A small command-line tool that connects to the public Coinbase market data feed
and prints order-book metrics for a chosen product (for example `BTC-USD`)
every 5 seconds. It also includes the cloud architecture for Part 2.

## Files

| File | What it does |
|------|--------------|
| `main.py` | Starts the program. Connects to Coinbase, keeps the order book up to date and prints the report every 5 seconds. |
| `streamlit_app.py` | Optional web page that shows the same metrics, refreshed every 5 seconds. Reuses everything from `main.py`. |
| `order_book.py` | The order book: two dictionaries `{price: quantity}`, one for bids and one for asks. |
| `metrics.py` | Calculates the averages, the forecasts (ARIMA and a naive baseline) and the forecast errors. |
| `test_metrics.py` | Small unit tests. |
| `model_selection/` | `collect_prices.py` and `compare_models.py`: only used to choose the forecast model, not needed to run the program (see [Choosing the forecast model](#choosing-the-forecast-model)). |
| `requirements.txt` | Python packages that the project needs. |
| `CODE_WALKTHROUGH.md` | A detailed explanation of the program flow and the code. |
| `architecture.md` | Architecture of the Part 1 proof of concept: components, data flow, threads and error handling. |

## Setup (Python 3.10 or newer)

```bash
python3 -m venv .venv                 # create a virtual environment
source .venv/bin/activate             # activate it (Windows: .venv\Scripts\activate)
pip install -r requirements.txt       # install the packages into the venv
```

## Run

```bash
python main.py BTC-USD      # or ETH-EUR, ETH-USD, ...  (default is BTC-USD)
```

Press `Ctrl+C` to stop. You do not need a Coinbase account or an API key.

### Optional: web page (Streamlit)

The same metrics can also be shown in a simple web page:

```bash
streamlit run streamlit_app.py               # BTC-USD
streamlit run streamlit_app.py -- ETH-EUR    # another product (note the --)
```

Then open http://localhost:8501. The page refreshes every 5 seconds. It uses
the same code as the command line (`main.py`, `order_book.py`, `metrics.py`);
only the display is different. The command line works exactly as before.

Example output:

```
===== BTC-USD at 04:18:47 =====
Highest bid : 45,311.39  (quantity 1.11991630)
Lowest ask  : 45,311.40  (quantity 0.22579183)
Biggest bid/ask difference seen so far: 7.69
Average mid-price, last  1 min: 45,310.27
Average mid-price, last  5 min: 45,321.95
Average mid-price, last 15 min: 45,321.95
Forecasted mid-price in 60 seconds (ARIMA): 45,312.35
Average forecast error on previous 60-second forecasts:
  last  1 min:  ARIMA 12.17   |   naive baseline 14.50
  last  5 min:  ARIMA 12.17   |   naive baseline 14.50
  last 15 min:  ARIMA 12.17   |   naive baseline 14.50
```

## Run the tests

```bash
python -m pytest
```

## How it works

1. **Data feed.** The program connects to the public Coinbase Advanced Trade
   WebSocket (`wss://advanced-trade-ws.coinbase.com`) and subscribes to the
   `level2` channel for the product. Coinbase first sends a **snapshot** of the
   whole order book, followed by **updates**. Each update sets a new quantity
   for one price level. A quantity of `0` means that the price level was removed.
2. **Order book.** The order book is a dictionary with two inner
   dictionaries, `{"bids": {price: quantity}, "asks": {price: quantity}}`. The
   highest bid is `max(bids)` and the lowest ask is `min(asks)`.
3. **Every second**, the main loop works out the mid-price
   `(highest bid + lowest ask) / 2` and stores it with `add_mid_price()`.
4. **Every 5 seconds**, it prints the report.

How each metric is calculated:

| Question | How it is answered |
|----------|--------------------|
| Highest bid / lowest ask and their quantities | Read from the live order book. |
| Biggest difference between highest bid and lowest ask so far | `lowest ask - highest bid` is checked after **every** feed message, and the largest value is kept. |
| Average mid-price over the last 1, 5 and 15 minutes | Average of the mid-prices sampled once per second in that time window. |
| Forecasted mid-price in 60 seconds | An **ARIMA(1,1,1)** model from the open-source `statsmodels` library is fitted on the mid-prices from the last 5 minutes (one per second). It then forecasts 60 steps, which is 60 seconds, ahead. A new forecast is made every second. |
| Average forecasting error over the last 1, 5 and 15 minutes | Each forecast is stored with the time it is meant for (now + 60 s). When that time arrives, `abs(predicted - actual mid-price)` is recorded. The report shows the average of the errors recorded in each time window. The same is done for a **naive baseline** ("the price in 60 s = the price now"), so you can see whether the model is actually better than doing nothing. |

The prices and errors are in the **quote currency**, the second part of the
product name (USD for `BTC-USD`). Quantities are in the **base currency**, the
first part (BTC for `BTC-USD`).

## Choosing the data feed

Coinbase has several public WebSocket feeds with order book data. I compared
them by connecting to each one without an API key and reading the raw
messages for BTC-USD:

| Feed and channel | Works without API key? | Full order book? | Message sequence numbers? |
|------------------|:----------------------:|:----------------:|:-------------------------:|
| Exchange feed (`ws-feed.exchange.coinbase.com`), `level2` (`l2update` messages) | No: "level2, level3, and full channels now require authentication" | – | – |
| Exchange feed, `level2_batch` | Yes | Yes (about 10,500 bids and 27,600 asks) | **No** |
| Exchange feed, `ticker` | Yes | **No**: only the best bid and ask, sent when a trade happens | Yes |
| **Advanced Trade feed (`advanced-trade-ws.coinbase.com`), `level2`** (used) | **Yes** | **Yes** (about the same size) | **Yes** (`sequence_num`) |

I chose the Advanced Trade `level2` channel because:

- **It's the only option that has all three.** It needs no API key, it sends
  the whole order book, and it numbers every message.
- **Sequence numbers let me detect lost data.** If message 42 is missing
  between 41 and 43, the program knows its copy of the book may be wrong. It
  reconnects and gets a fresh snapshot. `level2_batch` would have given the
  same order book, but a lost message there would go unnoticed and the book
  would quietly be wrong.
- **The data matches the challenge's schema.** Each change has named fields,
  `side`, `price_level` and `new_quantity`, like the challenge's `side`,
  `price_level` and `quantity`. The Exchange feed sends unnamed lists such as
  `['buy', '44791.95', '0.43']`.
- **It's Coinbase's current API**, and updates arrive as they happen. The
  `level2_batch` channel groups them and sends them about every 50 ms.

The ticker channel was ruled out because it isn't an order book. It only
sends the best bid and ask (with their sizes), and only when a trade
happens, so between trades the numbers don't change even if the order book
does.

One difference from the challenge's wording: Coinbase calls sellers
`"offer"`, not `"ask"`. The program treats both as asks.

## Choosing the forecast model

Instead of guessing, I compared 3 models on **20 minutes of live BTC-USD data**
(1,192 one-second mid-prices). Every 5 seconds, each model received only the
previous 5 minutes of prices and forecast the price 60 seconds later. Its
forecast was then compared with the real price. There were 166 test forecasts
per model.

| Model | Average error (USD) | Compared with naive | Time per forecast |
|-------|-------------------:|--------------------:|------------------:|
| ARIMA(1,1,1) (statsmodels) | **34.54** | −0.3% | 13 ms |
| Naive baseline | 34.63 | — | ~0 ms |
| NumPy linear trend (`np.polyfit`) | 49.76 | +43.7% | 0.1 ms |

What the results show:
- **The straight line, which was my first version, was clearly the worst.**
  Extending a 5-minute trend overreacts to short movements that don't
  continue. That is why I replaced it.
- **ARIMA and the naive baseline are practically equal.** The 0.3% difference
  is noise. Over 60 seconds, the price moves almost randomly, so "the price
  stays the same" is very hard to beat.
- I use ARIMA because it is a standard open-source time-series model, and it
  was the best in the test. The tool also shows the naive baseline error next
  to it, so it is always visible whether ARIMA adds any value.
- **Limits of the test:** it covers only 20 minutes of one product in a calm
  market, and the test forecasts overlap in time. A real model choice would
  need days or weeks of data covering different market conditions. The Part 2
  architecture stores that history. Models like gradient boosting
  (`HistGradientBoostingRegressor`) are only worth trying once that much data
  exists.

The 20-minute recording used for the table above is included in the repo
as [model_selection/prices_btc_usd_20min.csv](model_selection/prices_btc_usd_20min.csv)
(one row per second: `timestamp, mid_price`). To reproduce the table exactly:

```bash
python model_selection/compare_models.py
```

To repeat the experiment on fresh data:

```bash
python model_selection/collect_prices.py BTC-USD 20   # record 20 minutes to /tmp/prices.csv
python model_selection/compare_models.py /tmp/prices.csv
```

New recordings are written to `/tmp` on purpose: they never overwrite the
included file, and when the project folder was inside OneDrive, writing a
file there every second caused a timeout error.

## Assumptions

- "Since the program started" is what "seen so far" means. The biggest spread
  is not saved when the program stops.
- The average mid-price is the average of **one sample per second**, so every
  second counts equally. This is a time-weighted average, not an average over
  feed messages.
- Until 1, 5 or 15 minutes have passed, each window shows the average of the
  data collected so far. Right after start-up, the three values are therefore
  the same.
- The forecast needs at least 30 seconds of data. Before that, and for the
  errors until the first forecast is 60 seconds old, the report shows `n/a`.
- ARIMA is fitted again every second on the last 5 minutes only. This takes
  about 13 ms, which is fast enough for one product. It is a proof of concept,
  not a trading model: as the experiment shows, it is about as good as the
  naive baseline.
- Each forecast error is the error of a forecast made 60 seconds earlier. Errors
  are grouped by the time the error was **measured**.
- If a message sequence number is skipped (data was lost), the program
  reconnects. The new connection sends a fresh snapshot, so the order book
  becomes correct again. The program also reconnects automatically if the
  connection drops. While disconnected, the order book is emptied, so no
  out-of-date prices are recorded until the fresh snapshot arrives.
- Prices and quantities are stored as Python `float`s, as the challenge schema
  says. A production system would use `Decimal` to avoid rounding errors.
- `truststore` makes Python use the operating system's certificate store. This
  helps on company networks with a TLS-inspecting proxy.

## Working with AI

I used an AI coding agent for most of this. It wrote the bulk of the code,
the tests and the first drafts of the docs. My job was mostly to steer it
and to question what it gave me.

The first version it produced worked, but I couldn't have explained it in
an interview: asyncio, lots of classes, several "providers". So I asked it
to start again with something I could actually read: three small files with
plain functions, dictionaries and for loops. Then I went through every file
line by line and asked about anything that didn't make sense to me. Some of
those questions were just me learning (why are sellers called "offer"? It
turns out Coinbase never sends "ask"), but a couple of them found real
problems.

The one I'm happiest about is a subtle bug. I asked whether every forecast
actually gets checked, and while answering, it turned out that when the
connection drops, the old order book just sits in memory during the
reconnect. For those few seconds the program kept recording prices from a
book that was no longer true, and scored forecasts against them. Nothing
crashed, the numbers looked fine, and it never happened in any of my test
runs because the connection never dropped. It's a two-line fix (empty the
book when the connection closes), but I wouldn't have known to look for it
if I hadn't kept asking.

The forecast was another one. The agent's first choice was a straight-line
trend. I wasn't sure that was any good, so I asked it to compare it against
ARIMA and a "price stays the same" baseline on 20 minutes of live data. The
straight line was 44% worse than doing nothing. Again, nothing looked wrong
until there was something to compare it with.

The earliest mistake was in the data feed itself. The first version could
use two Coinbase feeds: the newer Advanced Trade feed, and the older
Exchange feed, whose `level2` channel sends a snapshot followed by
`l2update` messages. Neither worked. The Advanced Trade address had a typo
(`advanced-trade-wss` instead of `advanced-trade-ws`), so it never
connected. The old `level2` channel did connect, but Coinbase refused the
subscription: "level2, level3, and full channels now require
authentication". So without an API key, the `l2update` route gave no order
book data at all. Instead of finding the typo, the agent switched to the old
feed's `ticker` channel, which is public, and made it the default. The
program printed numbers and looked like it worked, but the ticker only sends
the best bid and ask when a trade happens. It isn't the order book the
challenge is about. Something felt off about it, so I had each feed tested
directly and read the raw messages. With the typo fixed, the Advanced Trade
`level2` channel sent the full order book (over 10,000 bids and 27,000 asks
for BTC-USD) without an API key.

Where I wouldn't let an agent work alone: anything that decides whether the
numbers are right, like how the order book is rebuilt from the feed, what
happens on a gap or a reconnect, and the time windows for the averages and
errors. Mistakes there don't crash anything, they just quietly produce
believable wrong numbers, and a finance team would be making decisions on
them. I also wouldn't hand it API keys or cloud credentials.

---

# Part 2 – Cloud architecture (AWS + Snowflake + dbt)

```mermaid
flowchart TB
    CB[("Coinbase WebSocket<br/>level2 + heartbeats")]

    subgraph AWS["AWS – ingestion (always on)"]
        I1["Ingestor A<br/>ECS Fargate, AZ 1"]
        I2["Ingestor B<br/>ECS Fargate, AZ 2"]
        KDS[["Kinesis Data Streams<br/>7-day replay buffer"]]
        FH["Kinesis Data Firehose"]
        S3[("S3 landing bucket<br/>raw messages + top-of-book,<br/>by product / date / hour")]
        CW["CloudWatch alarms<br/>disconnects, gaps, lag"]
    end

    subgraph SF["Snowflake"]
        PIPE["Snowpipe<br/>auto-ingest new files"]
        RAW[("RAW<br/>JSON as VARIANT")]
        subgraph DBT["dbt models"]
            STG["staging<br/>parse + de-duplicate"]
            MART["marts<br/>spreads, mid-price averages"]
            FCT["forecasts + forecast errors"]
        end
        ML["SNOWFLAKE.ML.FORECAST<br/>retrained every run"]
        APP["Streamlit in Snowflake<br/>dashboard"]
    end

    AF{{"Airflow (MWAA)<br/>every 5 minutes"}}
    USERS(["Finance team"])

    CB --> I1 & I2
    I1 & I2 --> KDS --> FH --> S3
    S3 --> PIPE --> RAW --> STG --> MART --> FCT
    MART --> ML --> FCT
    MART --> APP
    FCT --> APP --> USERS
    AF -. "dbt build" .-> DBT
    AF -. "train + forecast" .-> ML
    I1 & I2 -. health .-> CW
    KDS -. lag .-> CW
```

## Summary of the choices

The design has four steps: **collect → store → calculate → show**. Collecting
must never stop and never lose data, so it does as little as possible. All the
calculations happen later, in Snowflake, from the stored data.

### 1. Collect: two ingestors on AWS

- **Two ingestor containers** on **ECS Fargate**, in two different
  availability zones, both subscribed to the same products. If one
  disconnects or restarts, the other still receives every message. This is
  the main protection against losing data.
- Each ingestor is the Part 1 listener: it keeps the order book in memory,
  checks sequence numbers and resubscribes for a fresh snapshot after a gap.
- It writes **two kinds of records**:
  1. **Every raw message**, unchanged, with the ingestor ID and the time it
     was received. This is the full history; anything can be recalculated
     from it later.
  2. **One small top-of-book record per second**: highest bid and lowest ask
     with their quantities, the biggest spread seen during that second, and a
     flag saying whether the book was complete (no gap, not reconnecting).
- Why calculate the top of the book in the ingestor? Rebuilding an order book
  from millions of updates is simple in Python (a dictionary, as in Part 1)
  but slow and hard to read in SQL. With the top-of-book records, every dbt
  model can stay plain SQL.

### 2. Store: Kinesis, S3 and Snowpipe

- **Kinesis Data Streams** is a buffer that keeps every record for 7 days.
  If anything after it fails, the records can be replayed. The partition key
  is the product, so each product's records stay in order.
- **Kinesis Data Firehose** writes the records to an **S3** landing bucket,
  in folders by product, date and hour. S3 is the permanent copy.
- **Snowpipe** loads each new S3 file into Snowflake automatically, a few
  seconds to a minute after it lands. The data goes into **RAW** tables as
  `VARIANT` (JSON) columns, so a change in Coinbase's message format does not
  break the load.

### 3. Calculate: dbt and Snowflake ML, run by Airflow every 5 minutes

**Airflow (MWAA)** runs one DAG every 5 minutes:

1. `dbt build` for the staging and mart models (models plus their tests).
2. Train and run the forecast (`SNOWFLAKE.ML.FORECAST`).
3. `dbt build` for the forecast-error models.

| dbt model | What it does |
|-----------|--------------|
| `stg_top_of_book` | Parses the JSON. Both ingestors send a record for the same product and second, so it keeps **one per second**: a record whose book was complete, preferring ingestor A. |
| `stg_l2_messages` | Parses the raw messages. Used for checks and for rebuilding history, not for the dashboard. |
| `fct_top_of_book` | One row per product per second: highest bid, lowest ask, their quantities, spread and mid-price. Incremental: only new seconds are added each run. |
| `fct_spread_summary` | The **biggest spread seen so far**: a running maximum over the per-second maximum spreads. |
| `fct_mid_price_averages` | Average mid-price over the **last 1, 5 and 15 minutes**, using window functions over the per-second rows. |
| `fct_forecasts` | The forecasts written by step 2. |
| `fct_forecast_errors` | Joins each forecast to the real mid-price 60 seconds after it was made, takes the absolute difference, and averages it over the last 1, 5 and 15 minutes. |

**The forecast.** `ML.FORECAST` always forecasts from the **end of its
training data**, so to forecast from "now" it must be trained again on the
latest prices. The model is retrained every run. A single training call can
handle many series, so one call per run makes **one forecast every 10
seconds** of the last 5 minutes: each forecast is its own series, trained on
the 5 minutes of per-second mid-prices before it, forecasting 60 steps (60
seconds) ahead. This gives the error averages enough forecasts to be
meaningful (about 6 per minute). The 10-second spacing is a setting: more
forecasts means more training cost.

**Data quality with dbt tests**, run every time:

- `unique` and `not_null` on product + second in `fct_top_of_book`.
- The highest bid must be lower than the lowest ask (a custom test). If not,
  the book was rebuilt wrongly.
- **Source freshness**: an alert if no new top-of-book data has arrived for
  2 minutes, for example because both ingestors are down.

### 4. Show: Streamlit in Snowflake

- A **Streamlit in Snowflake** app shows the Part 1 insights per product:
  current highest bid and lowest ask with quantities, biggest spread so far,
  1/5/15-minute average mid-prices, the latest forecast, and the average
  forecast errors.
- It runs inside Snowflake and reads the mart tables directly, so no data
  leaves Snowflake and access is controlled by Snowflake roles.
- The numbers are at most about 5 minutes old, which the challenge allows.

### Operations and cost

- **CloudWatch** alarms on ingestor disconnects (especially both at once),
  sequence gaps and Kinesis lag. **Airflow** alerts on failed runs, including
  failed dbt tests.
- Snowflake compute runs only while a job runs: an **X-Small warehouse with
  auto-suspend**, and a **resource monitor** that caps monthly credits.
- Everything is managed: there are no servers to maintain.

### Assumptions

- "Biggest spread seen so far" means since data collection started.
- The dashboard shows insights up to about 5 minutes old (batch, as allowed).
- A forecast is made every 10 seconds instead of every second, to keep the
  ML training cost reasonable in batch mode.

### Possible alternatives

- **Firehose straight into Snowflake** (Firehose supports Snowflake as a
  destination) or **Snowpipe Streaming**, to remove the S3 step and get
  data into Snowflake faster. The S3 copy is kept here because it is the
  cheapest long-term backup and lets the whole history be reloaded.
- **dbt Cloud** or **Snowflake Tasks** instead of Airflow, if no Airflow is
  already in place.
- **A dbt Python model with ARIMA** (as in Part 1) instead of
  `ML.FORECAST`, if more control over the model is needed.
- **Power BI or Tableau** instead of Streamlit, if Finance already uses them.
- **StreamSets** for the ingestion, if the company already uses it. Its
  WebSocket origin and Kinesis, S3 and Snowflake destinations need little
  custom code, and it adds built-in monitoring and error handling. The
  order-book logic (resync after a gap, top-of-book per second) would still
  need custom handling.
