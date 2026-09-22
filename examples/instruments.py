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

    # pnl_for_move: sign of price_diff passes straight through, so the caller
    # picks the sign convention -- (exit-entry) for a long, (entry-exit) for a short
    long_pnl = eur.pnl_for_move(1.1050 - 1.1000, lots=1.0)
    print(f"{eur.symbol} pnl_for_move (long, +50 pips, 1 lot): {long_pnl:.2f} USD")

    jpy_pnl = jpy.pnl_for_move(150.50 - 150.00, lots=1.0, price=150.50)
    print(f"{jpy.symbol} pnl_for_move (long, +0.50, 1 lot, price=150.50): {jpy_pnl:.2f} USD")

    print("Registered symbols:", list(SYMBOL_REGISTRY.keys()))


if __name__ == '__main__':
    instruments_example()