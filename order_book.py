# Co-authored by Saurabh Suman and GitHub Copilot
"""The order book, stored as a plain dictionary.

    book = {
        "bids": {price: quantity, ...},   people who want to BUY
        "asks": {price: quantity, ...},   people who want to SELL
    }
"""


def new_book():
    return {"bids": {}, "asks": {}}


def clear_book(book):
    book["bids"] = {}
    book["asks"] = {}


def update_book(book, side, price_level, quantity):
    """Set the quantity at one price level. Quantity 0 means the level is gone."""
    price_level = float(price_level)
    quantity = float(quantity)

    if side == "bid":
        levels = book["bids"]
    elif side in ("ask", "offer"):  # Coinbase calls asks "offer"
        levels = book["asks"]
    else:
        return

    if quantity == 0:
        levels.pop(price_level, None)
    else:
        levels[price_level] = quantity


def best_bid(book):
    """Highest bid as (price, quantity), or None if there are no bids."""
    if not book["bids"]:
        return None
    price = max(book["bids"])
    return price, book["bids"][price]


def best_ask(book):
    """Lowest ask as (price, quantity), or None if there are no asks."""
    if not book["asks"]:
        return None
    price = min(book["asks"])
    return price, book["asks"][price]
