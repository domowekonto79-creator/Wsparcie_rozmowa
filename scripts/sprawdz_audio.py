"""Nagrywa mikrofon i dźwięk systemu do mic.wav i loopback.wav (16 kHz mono, 16 bit).

Użycie: uv run python scripts/sprawdz_audio.py [--sekundy 5] [--folder .]
"""
import argparse
import time
import wave
from pathlib import Path

from wsparcie_rozmowa.audio.capture import CaptureManager


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sekundy", type=float, default=5.0)
    parser.add_argument("--folder", type=Path, default=Path("."))
    args = parser.parse_args()

    buffers = {"mic": bytearray(), "loopback": bytearray()}
    capture = CaptureManager(buffers["mic"].extend, buffers["loopback"].extend)
    capture.start()
    print(f"Mikrofon: {capture.mic_name}")
    print(f"Wyjście:  {capture.loopback_name}")
    print(f"Nagrywam {args.sekundy:.0f} s - mów coś i puść dźwięk w słuchawkach...")
    time.sleep(args.sekundy)
    print("Przechwyt sprawny:", capture.healthy())
    capture.stop()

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
