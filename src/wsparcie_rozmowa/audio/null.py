from typing import Callable


class NullCapture:
    """Przechwyt, który nic nie nagrywa (tryb demo)."""

    def __init__(self, on_mic: Callable[[bytes], None], on_loopback: Callable[[bytes], None]) -> None:
        pass

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def restart(self) -> None:
        pass

    def healthy(self) -> bool:
        return True
