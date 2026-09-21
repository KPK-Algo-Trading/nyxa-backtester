from nyxa_backtester import *


def instruments_example():
    eur = get_instrument("EURUSD")
    jpy = get_instrument("USDJPY")

    print(f"{eur.symbol}: point_size={eur.point_size}, quote_currency_is_usd={eur.quote_currency_is_usd}")
    print(f"  tick_value (no price needed): {eur.tick_value()}")

    print(f"{jpy.symbol}: point_size={jpy.point_size}, quote_currency_is_usd={jpy.quote_currency_is_usd}")
    try:
        jpy.tick_value()  # USD-base symbol -- raises without a price
    except ValueError as e:
        print(f"  tick_value() with no price raises: {e}")
    print(f"  tick_value(price=150.00): {jpy.tick_value(price=150.00)}")

    # Swap weekday multiplier -- Wednesday is 3x for both, per each symbol's
    # own MT5 Swap rates table (not assumed universal, just true for these two)
    print(f"{eur.symbol} Wednesday swap multiplier: {eur.swap_multiplier_for_weekday(2)}")

    print("Registered symbols:", list(SYMBOL_REGISTRY.keys()))


if __name__ == '__main__':
    instruments_example()