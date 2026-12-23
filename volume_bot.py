# TESTNET ONLY. Order book par buy -> sell round trips.
import os
import time
import uuid
import asyncio
from decimal import Decimal, ROUND_DOWN

from polyester import AsyncPolyester, POLYESTER_TESTNET_ENVIRONMENT
from polyester.models import OrderId

SYMBOL = "BTC-USDT"
LEG = Decimal("510")        # har order ka size (USDT)
TARGET = Decimal("10000")   # total volume
DURATION = 300              # seconds
SLIPPAGE_BPS = 100


async def trade(client, side, amount):
    args = {"symbol": SYMBOL, "side": side, "order_type": "market",
            "tif": "ioc", "max_slippage_bps": SLIPPAGE_BPS}
    args["max_quote_debit" if side == "buy" else "quote_proceeds"] = str(amount)

    preview = await client.orders.preview(**args)
    if not preview.admissible:
        raise RuntimeError(f"{side} rejected: {preview.rejection!r}")

    created = await client.orders.create(
        client_order_id="vol-" + uuid.uuid4().hex[:24], **args)
    if not created.order_id:
        raise RuntimeError("Order ID nahi mila, app check karo")

    details = await client.orders.wait_for_order_trades_complete(
        key=OrderId(created.order_id), timeout=20.0)
    if details.order is None or details.order.cum_qty is None:
        raise RuntimeError("Fill verify nahi hua, app check karo")

    candles = (await client.market_data.get_candles(
        symbol=SYMBOL, timeframe="5m", limit=2)).candles
    price = Decimal(str(max(candles, key=lambda c: int(c.ts_sec)).close))
    return details.order.cum_qty.as_decimal() * price   # andazan value


async def main():
    async with AsyncPolyester(
        environment=POLYESTER_TESTNET_ENVIRONMENT,
        api_key_id=os.environ["POLYESTER_API_KEY_ID"],
        api_private_key=os.environ["POLYESTER_API_PRIVATE_KEY"],
        default_account_id=os.environ["POLYESTER_ACCOUNT_ID"],
    ) as client:
        await client.wait_for_catalogs()

        volume, start = Decimal("0"), time.monotonic()
        pause = DURATION / float(TARGET / (2 * LEG))

        while volume < TARGET and time.monotonic() - start < DURATION:
            round_start = time.monotonic()

            bought = await trade(client, "buy", LEG)
            if bought <= 0:
                raise RuntimeError("Buy fill nahi hua, book khali ho sakti hai")
            volume += bought

            amount = (bought * Decimal("0.99")).quantize(Decimal("0.01"), ROUND_DOWN)
            volume += await trade(client, "sell", amount)

            print(f"Volume: ~${volume:.0f} | {time.monotonic() - start:.0f}s")
            if volume < TARGET:
                await asyncio.sleep(max(0, pause - (time.monotonic() - round_start)))

        print(f"DONE: ~${volume:.0f}")


if __name__ == "__main__":
    asyncio.run(main())
