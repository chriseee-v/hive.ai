"""Try the exact packet variants sniffed from the MohuanLED app.

Each step prints a number and pauses, so you can note which one lights
the strip. All packets are valid app traffic - they cannot damage anything.
"""
import asyncio
import time

import bojia_control as b

STEPS = [
    ("power on, app 6-byte form", "6996060101"),
    ("power on + white, app form", "6996060101ffffff7f"),
    ("red, level 0xff", "69960502ff0000ff"),
    ("red, level 0x7f", "69960502ff00007f"),
    ("bare power on (5-byte)", "6996020101"),
    ("red, no level byte", "69960502ff0000"),
    ("white, level 0xff", "69960502ffffffff"),
    ("red, level 0xff (repeat)", "69960502ff0000ff"),
]


async def main() -> None:
    devices = await b.scan(8.0, 90.0)
    found = next((d for d in devices if d["likely"]), None)
    if not found:
        print("Light never advertised in 90s.")
        return

    print(f"Using {found['name']} ({found['address']})\n")
    async with b.Light(found["address"], found["name"], found["device"]) as light:
        await asyncio.sleep(0.5)
        for i, (label, packet_hex) in enumerate(STEPS, 1):
            packet = bytes.fromhex(packet_hex)
            try:
                await light.send(packet)
                print(f"[{i}] {time.strftime('%H:%M:%S')} sent {packet_hex:<20} {label}")
            except Exception as exc:
                print(f"[{i}] FAILED {packet_hex}: {exc}")
            await asyncio.sleep(2.5)
        print("\nkeeping link open 5s ...")
        await asyncio.sleep(5)
    print("done")


asyncio.run(main())
