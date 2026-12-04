"""Nagrywa mikrofon i dźwięk systemu do mic.wav i loopback.wav (16 kHz mono, 16 bit).

Użycie: uv run python scripts/sprawdz_audio.py [--sekundy 5] [--folder nagrania_test]
Czasy start/stop pokazują, na ile restart przechwytu (co ~1 s przy braku urządzenia) blokuje okno.
"""
import argparse
import sys
import time
import wave
from pathlib import Path

from wsparcie_rozmowa.audio.capture import CaptureManager
from wsparcie_rozmowa.audio.types import CaptureError


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sekundy", type=float, default=5.0)
    parser.add_argument("--folder", type=Path, default=Path("nagrania_test"))
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # polskie nazwy urządzeń czytelne także w Git Bash

    buffers = {"mic": bytearray(), "loopback": bytearray()}
    capture = CaptureManager(buffers["mic"].extend, buffers["loopback"].extend)
    t0 = time.perf_counter()
    try:
        capture.start()
    except CaptureError as e:
        print(f"Błąd przechwytu po {(time.perf_counter() - t0) * 1000:.0f} ms: {e}")
        sys.exit(1)
    print(f"Start przechwytu: {(time.perf_counter() - t0) * 1000:.0f} ms")
    try:
        print(f"Mikrofon: {capture.mic_name}")
        print(f"Wyjście:  {capture.loopback_name}")
        print(f"Nagrywam {args.sekundy:.0f} s - mów coś i puść dźwięk w słuchawkach...")
        time.sleep(args.sekundy)
        print("Przechwyt sprawny:", capture.healthy())
    finally:
        t0 = time.perf_counter()
        capture.stop()
        print(f"Stop przechwytu: {(time.perf_counter() - t0) * 1000:.0f} ms")

    args.folder.mkdir(parents=True, exist_ok=True)
    for name, data in buffers.items():
        path = args.folder / f"{name}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(bytes(data))
        print(f"{path}: {len(data) / 32000:.1f} s audio")


if __name__ == "__main__":
    main()
