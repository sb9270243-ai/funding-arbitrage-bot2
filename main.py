import requests
import time

def get_binance_funding_rates():
    url = "https://fapi.binance.com/fapi/v1/premiumIndex"

    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()

        data = response.json()

        print("\n===== BINANCE FUNDING RATES =====")

        for coin in data:
            symbol = coin.get("symbol", "")
            rate = float(coin.get("lastFundingRate", 0))
            percentage = rate * 100

            if symbol.endswith("USDT"):
                print(f"{symbol}: {percentage:.5f}%")

    except requests.RequestException as error:
        print("API Error:", error)


if __name__ == "__main__":
    while True:
        get_binance_funding_rates()
        print("\nNext update in 60 seconds...")
        time.sleep(60)
