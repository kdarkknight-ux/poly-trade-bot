# TESTNET ONLY. Saare USDT markets par buy -> sell.
import os, time, uuid, asyncio
from decimal import Decimal
from polyester import AsyncPolyester, POLYESTER_TESTNET_ENVIRONMENT, PolyesterApiError
from polyester.models import OrderId

LEG = Decimal("510")
TARGET = Decimal("50000")   # sab markets ka total
DURATION = 300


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


async def main():
    async with AsyncPolyester(
        environment=POLYESTER_TESTNET_ENVIRONMENT,
        api_key_id=os.environ["POLYESTER_API_KEY_ID"].strip(),
        api_private_key=os.environ["POLYESTER_API_PRIVATE_KEY"].strip(),
        default_account_id=os.environ["POLYESTER_ACCOUNT_ID"].strip(),
    ) as client:
        await client.wait_for_catalogs()
        overview = await client.market_overview.list(limit=100)
        markets = [m.symbol for m in overview.markets if m.symbol.endswith("-USDT")]
        print("Markets:", markets)

        volume, i, start = Decimal("0"), 0, time.monotonic()
        while markets and volume < TARGET and time.monotonic() - start < DURATION:
            symbol = markets[i % len(markets)]
            try:
                bought, value = await trade(client, symbol, "buy", max_quote_debit=str(LEG))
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
