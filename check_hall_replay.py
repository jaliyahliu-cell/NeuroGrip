"""Replay a local NG1 CSV in this process only. Does not access USB, HTTP or SQLite."""
import argparse
import asyncio
import csv
from statistics import median

from fastapi import HTTPException
import sensors


async def replay(path, rest_seconds, held_seconds):
    sensors.reset()
    targets = [(rest_seconds, "rest")] + [(t, "held") for t in held_seconds]
    with open(path, encoding="utf-8-sig", newline="") as stream:
        start = None
        for row in csv.DictReader(stream):
            now = int(row["t_ms"])
            if start is None:
                start = now
            keys = ("t_ms", "seq", "hall_raw", "fsr_raw", "emg_raw")
            sensors.ingest(("NG1," + ",".join(row[k] for k in keys)).encode("ascii"))
            if not targets or now - start < round(targets[0][0] * 1000):
                continue
            _, step = targets.pop(0)
            samples = [f["hall_raw"] for _, f in list(sensors.frames)[-15:]]
            print(f"{(now-start)/1000:.2f}s {step}", end=" ")
            if samples and None not in samples:
                print("median", median(samples), "range", max(samples)-min(samples), end=" ")
            try:
                print("OK", await sensors.calibrate(step, "hall_raw"))
            except HTTPException as error:
                print(error.status_code, error.detail)
    print(sensors.counts)
    if targets:
        print("Beyond recording duration:", targets)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("--rest", type=float, default=10)
    parser.add_argument("--held", type=float, nargs="+", default=[20, 30, 38, 43, 44])
    args = parser.parse_args()
    if not 0 <= args.rest < min(args.held):
        parser.error("Use a nonnegative rest time before all held times.")
    asyncio.run(replay(args.csv, args.rest, sorted(args.held)))
