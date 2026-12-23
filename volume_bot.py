# TESTNET ONLY. Order book par buy -> sell round trips.
import os
import time
import uuid
import asyncio
from decimal import Decimal

from polyester import AsyncPolyester, POLYESTER_TESTNET_ENVIRONMENT
from polyester.models import OrderId

SYMBOL = "BTC-USDT"
LEG = Decimal("510")        # har buy ka size (USDT)
TARGET = Decimal("10000")   # total volume
DURATION = 300              # seconds
SLIPPAGE_BPS = 100


async def trade(client, side, **size):
    created = await client.orders.create(
        symbol=SYMBOL, side=side, order_type="market", tif="ioc",
        max_slippage_bps=SLIPPAGE_BPS,
        client_order_id="vol-" + uuid.uuid4().hex[:24], **size)

    details = await client.orders.wait_for_order_trades_complete(
        key=OrderId(created.order_id), timeout=20.0)
    order = details.order
    if order is None or order.avg_price is None:
        raise RuntimeError(f"{side} fill nahi hua, app check karo")
    return order.cum_qty, order.cum_qty.as_decimal() * order.avg_price


async def main():
    async with AsyncPolyester(
        environment=POLYESTER_TESTNET_ENVIRONMENT,
        api_key_id=os.environ["POLYESTER_API_KEY_ID"].strip(),
        api_private_key=os.environ["POLYESTER_API_PRIVATE_KEY"].strip(),
        default_account_id=os.environ["POLYESTER_ACCOUNT_ID"].strip(),
    ) as client:
        await client.wait_for_catalogs()

        volume, start = Decimal("0"), time.monotonic()
        pause = DURATION / float(TARGET / (2 * LEG))

        while volume < TARGET and time.monotonic() - start < DURATION:
            round_start = time.monotonic()

            bought, value = await trade(client, "buy", max_quote_debit=str(LEG))
            volume += value

            # Jitna BTC khareeda utna hi becho (pair ke step par round down)
            qty = client.catalogs.floor_quantity_for_symbol(SYMBOL, bought)
            _, value = await trade(client, "sell", qty=qty)
            volume += value

            print(f"Volume: ~${volume:.0f} | {time.monotonic() - start:.0f}s")
            if volume < TARGET:
                await asyncio.sleep(max(0, pause - (time.monotonic() - round_start)))

        print(f"DONE: ~${volume:.0f}")


if __name__ == "__main__":
    asyncio.run(main())
