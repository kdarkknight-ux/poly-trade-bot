# TESTNET ONLY. Saare USDT markets par buy -> sell.
import os, time, uuid, asyncio
from decimal import Decimal, ROUND_DOWN
from polyester import (AsyncPolyester, POLYESTER_TESTNET_ENVIRONMENT,
                       PolyesterApiError, PolyesterError)
from polyester.models import OrderId

USE = Decimal("0.99")       # USDT balance ka 99%
MIN_LEG = Decimal("10")     # isse kam par tokens convert honge
TARGET = Decimal("200000")   # sab markets ka total
DURATION = 1800             # 30 minute
KEEP = set()                # jo token nahi bechne, jaise {"POL"}


def to_decimal(x):
    if hasattr(x, "as_decimal"):
        return x.as_decimal()
    return Decimal(str(x)) / Decimal(10**18)


async def balances(client, codes):
    rows = (await client.balances.list()).balances
    return {codes.get(int(r.asset_id)): to_decimal(r.available) for r in rows}


async def trade(client, symbol, side, **size):
    created = await client.orders.create(
        symbol=symbol, side=side, order_type="market", tif="ioc",
        max_slippage_bps=100,
        client_order_id="vol-" + uuid.uuid4().hex[:24], **size)
    order = (await client.orders.wait_for_order_trades_complete(
        key=OrderId(created.order_id), timeout=20.0)).order
    if order is None:
        raise RuntimeError(f"{symbol}: order verify nahi hua, app check karo")
    if order.avg_price is None:
        return None, Decimal("0")
    return order.cum_qty, order.cum_qty.as_decimal() * order.avg_price


async def convert_all(client, codes, markets):
    for coin, amount in (await balances(client, codes)).items():
        symbol = f"{coin}-USDT"
        if coin in KEEP or symbol not in markets or amount <= 0:
            continue
        try:
            limits = client.catalogs.order_limits_for_symbol(symbol)
            if limits and limits.max_market_qty_base:
                amount = min(amount, Decimal(limits.max_market_qty_base))
            qty = client.catalogs.floor_quantity_for_symbol(symbol, amount)
            _, value = await trade(client, symbol, "sell", qty=qty)
            print(f"Convert {coin} -> USDT: ~${value:.2f}")
        except PolyesterError as e:   # dust / minimum se kam
            print(coin, "convert skip:", e)


async def main():
    async with AsyncPolyester(
        environment=POLYESTER_TESTNET_ENVIRONMENT,
        api_key_id=os.environ["POLYESTER_API_KEY_ID"].strip(),
        api_private_key=os.environ["POLYESTER_API_PRIVATE_KEY"].strip(),
        default_account_id=os.environ["POLYESTER_ACCOUNT_ID"].strip(),
    ) as client:
        await client.wait_for_catalogs()
        config = await client.market_data.get_spot_config()
        codes = {int(a.ledger_id): a.asset for a in config.assets}
        overview = await client.market_overview.list(limit=100)
        markets = [m.symbol for m in overview.markets if m.symbol.endswith("-USDT")]
        all_markets = set(markets)
        print("Markets:", markets)

        volume, i, start = Decimal("0"), 0, time.monotonic()
        while markets and volume < TARGET and time.monotonic() - start < DURATION:
            symbol = markets[i % len(markets)]

            balance = (await balances(client, codes)).get("USDT", Decimal("0"))
            if balance * USE < MIN_LEG:
                print(f"USDT kam hai ({balance:.2f}), tokens convert kar raha hoon")
                await convert_all(client, codes, all_markets)
                await asyncio.sleep(3)
                balance = (await balances(client, codes)).get("USDT", Decimal("0"))

            leg = (balance * USE).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
            limits = client.catalogs.order_limits_for_symbol(symbol)
            if limits and limits.max_market_notional_quote:
                leg = min(leg, Decimal(limits.max_market_notional_quote))
            if leg < MIN_LEG:
                print("USDT balance/limit kam hai:", leg)
                break
            print(f"{symbol} | Balance: {balance:.2f} | Order: {leg}")

            try:
                bought, value = await trade(client, symbol, "buy", max_quote_debit=str(leg))
            except PolyesterApiError as e:
                print(symbol, "skip:", e)
                markets.remove(symbol)
                continue
            if bought is None:
                print(symbol, "skip: fill nahi hua")
                markets.remove(symbol)
                continue
            volume += value

            # Sell fail hua to bot ruk jayega
            qty = client.catalogs.floor_quantity_for_symbol(symbol, bought)
            _, value = await trade(client, symbol, "sell", qty=qty)
            volume += value
            i += 1
            print(f"{symbol} | Volume: ~${volume:.0f}")
            await asyncio.sleep(25)

        print(f"DONE: ~${volume:.0f}")


if __name__ == "__main__":
    asyncio.run(main())
