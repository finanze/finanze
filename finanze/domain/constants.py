from domain.dezimal import Dezimal

CAPITAL_GAINS_BASE_TAX = Dezimal(0.19)

SUPPORTED_CURRENCIES = ["EUR", "USD"]

FIAT_CURRENCIES = {
    "EUR",
    "USD",
    "GBP",
    "JPY",
    "AUD",
    "BRL",
    "CAD",
    "CHF",
    "CZK",
    "DKK",
    "HKD",
    "HUF",
    "IDR",
    "ILS",
    "INR",
    "KRW",
    "MXN",
    "MYR",
    "NOK",
    "NZD",
    "PHP",
    "PKR",
    "PLN",
    "RON",
    "RUB",
    "SEK",
    "SGD",
    "THB",
    "TRY",
    "TWD",
    "UAH",
    "ZAR",
    "ARS",
    "COP",
    "NGN",
    "BRL",
    "KES",
    "VND",
}

PUSD_SYMBOL = "PUSD"
PUSD_CONTRACT_ADDRESS = "0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb"

# Coins kept at one dollar, in which exchanges quote most of their pairs
USD_STABLECOINS = frozenset({"USDT", "USDC", "FDUSD", "BUSD", "TUSD", "DAI"})
