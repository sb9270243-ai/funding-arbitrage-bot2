         
import requests
import csv
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

BINANCE = "https://fapi.binance.com"
BYBIT = "https://api.bybit.com"
GATE = "https://api.gateio.ws/api/v4"
BITGET = "https://api.bitget.com"

TIMEOUT = 20
OUTPUT = "funding_spread.csv"


def get(url, params=None):
    r = requests.get(url, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def number(value):
    try:
        return float(value or 0)
    except (ValueError, TypeError):
        return 0.0


def symbol_key(symbol):
    return symbol.upper().replace("_", "").replace("-", "")


def normalize(rate, interval):
    # Convert funding rate to an 8-hour equivalent.
    interval = number(interval) or 8
    return rate * 8 / interval


def fetch_binance():
    result = {}

    try:
        funding = get(BINANCE + "/fapi/v1/premiumIndex")
        tickers = get(BINANCE + "/fapi/v1/ticker/24hr")

        ticker_map = {
            x["symbol"]: x for x in tickers
            if x["symbol"].endswith("USDT")
        }

        symbols = [
            x for x in funding
            if x["symbol"] in ticker_map
            and x["symbol"].endswith("USDT")
        ]

        def fetch_oi(item):
            symbol = item["symbol"]
            try:
                oi = get(
                    BINANCE + "/fapi/v1/openInterest",
                    {"symbol": symbol}
                )
                return symbol, number(oi.get("openInterest"))
            except Exception:
                return symbol, None

        oi_map = {}
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(fetch_oi, x) for x in symbols]
            for future in as_completed(futures):
                symbol, oi = future.result()
                oi_map[symbol] = oi

        for x in symbols:
            symbol = x["symbol"]
            ticker = ticker_map[symbol]
            rate = number(x.get("lastFundingRate"))
            price = number(x.get("markPrice"))
            oi = oi_map.get(symbol)

            result[symbol_key(symbol)] = {
                "coin": symbol,
                "Binance": {
                    "funding_8h": normalize(rate, 8),
                    "interval_h": 8,
                    "price": price,
                    "volume_usd": number(ticker.get("quoteVolume")),
                    "oi_usd": oi * price if oi is not None else None
                }
            }

    except Exception as e:
        print("Binance error:", e)

    return result


def fetch_bybit():
    result = {}

    try:
        data = get(
            BYBIT + "/v5/market/tickers",
            {"category": "linear"}
        )

        for x in data.get("result", {}).get("list", []):
            symbol = x.get("symbol", "")

            if not symbol.endswith("USDT"):
                continue

            interval = number(x.get("fundingIntervalHour")) or 8

            result[symbol_key(symbol)] = {
                "coin": symbol,
                "Bybit": {
                    "funding_8h": normalize(
                        number(x.get("fundingRate")), interval
                    ),
                    "interval_h": interval,
                    "price": number(x.get("markPrice")),
                    "volume_usd": number(x.get("turnover24h")),
                    "oi_usd": number(x.get("openInterestValue"))
                }
            }

    except Exception as e:
        print("Bybit error:", e)

    return result


def fetch_gate():
    result = {}

    try:
        contracts = get(GATE + "/futures/usdt/contracts")
        tickers = get(GATE + "/futures/usdt/tickers")

        contract_map = {
            x["name"]: x for x in contracts
            if x.get("in_delisting") is not True
        }

        ticker_map = {
            x["contract"]: x for x in tickers
        }

        items = []

        for contract, ticker in ticker_map.items():
            if not contract.endswith("_USDT"):
                continue

            if contract not in contract_map:
                continue

            items.append((contract, ticker, contract_map[contract]))

        def fetch_stats(item):
            contract, ticker, info = item

            try:
                stats = get(
                    GATE + "/futures/usdt/contract_stats",
                    {"contract": contract}
                )

                if isinstance(stats, list):
                    stats = stats[-1] if stats else {}

                oi_usd = number(
                    stats.get("open_interest_usd")
                )

            except Exception:
                oi_usd = None

            return contract, ticker, info, oi_usd

        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [
                pool.submit(fetch_stats, item) for item in items
            ]

            for future in as_completed(futures):
                contract, ticker, info, oi_usd = future.result()

                symbol = contract.replace("_", "")
                interval = number(
                    info.get("funding_interval")
                ) / 3600

                interval = interval or 8

                result[symbol_key(symbol)] = {
                    "coin": symbol,
                    "Gate.io": {
                        "funding_8h": normalize(
                            number(ticker.get("funding_rate")),
                            interval
                        ),
                        "interval_h": interval,
                        "price": number(ticker.get("mark_price")),
                        "volume_usd": number(
                            ticker.get("volume_24h_quote")
                        ),
                        "oi_usd": oi_usd
                    }
                }

    except Exception as e:
        print("Gate.io error:", e)

    return result


def fetch_bitget():
    result = {}

    try:
        data = get(
            BITGET + "/api/v3/market/tickers",
            {"category": "USDT-FUTURES"}
        )

        instruments = get(
            BITGET + "/api/v3/market/instruments",
            {"category": "USDT-FUTURES"}
        )

        interval_map = {}

        for item in instruments.get("data", []):
            if item.get("symbolType") == "crypto":
                interval_map[item["symbol"]] = (
                    number(item.get("fundInterval")) or 8
                )

        for x in data.get("data", []):
            symbol = x.get("symbol", "")

            if not symbol.endswith("USDT"):
                continue

            interval = interval_map.get(symbol, 8)
            price = number(x.get("markPrice"))

            oi = number(x.get("openInterest"))

            result[symbol_key(symbol)] = {
                "coin": symbol,
                "Bitget": {
                    "funding_8h": normalize(
                        number(x.get("fundingRate")),
                        interval
                    ),
                    "interval_h": interval,
                    "price": price,
                    "volume_usd": number(x.get("turnover24h")),
                    "oi_usd": oi * price if oi else None
                }
            }

    except Exception as e:
        print("Bitget error:", e)

    return result


def main():
    print("Starting 4-exchange scanner...")

    exchanges = [
        ("Binance", fetch_binance),
        ("Bybit", fetch_bybit),
        ("Gate.io", fetch_gate),
        ("Bitget", fetch_bitget)
    ]

    market = {}

    for name, function in exchanges:
        print("Fetching", name)

        try:
            data = function()

            for symbol, value in data.items():
                market.setdefault(symbol, {}).update(value)

            print(name, "coins:", len(data))

        except Exception as e:
            print(name, "failed:", e)

    rows = []

    for symbol, item in market.items():
        rates = []

        for exchange in [
            "Binance", "Bybit", "Gate.io", "Bitget"
        ]:
            if exchange in item:
                rates.append((
                    exchange,
                    item[exchange]["funding_8h"]
                ))

        if len(rates) < 2:
            continue

        highest = max(rates, key=lambda x: x[1])
        lowest = min(rates, key=lambda x: x[1])

        spread = highest[1] - lowest[1]

        row = {
            "Coin": item["coin"],
            "Exchanges": len(rates),
            "Highest_Exchange": highest[0],
            "Highest_Funding_8h_%": round(highest[1] * 100, 6),
            "Lowest_Exchange": lowest[0],
            "Lowest_Funding_8h_%": round(lowest[1] * 100, 6),
            "Spread_8h_%": round(spread * 100, 6)
        }

        for exchange in [
            "Binance", "Bybit", "Gate.io", "Bitget"
        ]:
            d = item.get(exchange, {})

            row[exchange + "_Funding_8h_%"] = (
                round(d["funding_8h"] * 100, 6)
                if d else None
            )
            row[exchange + "_Volume_USD"] = (
                d.get("volume_usd") if d else None
            )
            row[exchange + "_OI_USD"] = (
                d.get("oi_usd") if d else None
            )
            row[exchange + "_Price"] = (
                d.get("price") if d else None
            )

        rows.append(row)

    rows.sort(
        key=lambda x: x["Spread_8h_%"],
        reverse=True
    )

    if not rows:
        print("No comparable market data found.")
        return

    fields = list(rows[0].keys())

    with open(OUTPUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print("\n===== TOP FUNDING SPREADS =====")

    for row in rows[:30]:
        print(
            row["Coin"],
            row["Highest_Exchange"],
            row["Lowest_Exchange"],
            "Spread:", row["Spread_8h_%"], "%"
        )

    print("\nTotal comparable coins:", len(rows))
    print("CSV saved:", OUTPUT)
    print("Scan completed.")


if __name__ == "__main__":
    main()
    row["Highest_Exchange"],
            row["Lowest_Exchange"],
            "Spread:", row["Spread_8h_%"], "%"
        )

    print("\nTotal comparable coins:", len(rows))
    print("CSV saved:", OUTPUT)
    print("Scan completed.")


if __name__ == "__main__":
    main()
    
    
