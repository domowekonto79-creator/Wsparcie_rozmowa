import asyncio

from PySide6.QtWidgets import QDialog, QMessageBox, QWidget


async def run_dialog(dialog: QDialog) -> int:
    """Otwiera okno modalnie bez zagnieżdżonej pętli zdarzeń (bezpieczne z qasync).

    Zwraca kod wyniku z sygnału finished (dla QDialog: 1 = zaakceptowano).
    """
    future = asyncio.get_running_loop().create_future()

    def done(result: int) -> None:
        if not future.done():
            future.set_result(result)

    dialog.finished.connect(done)
    dialog.open()
    return await future


async def show_message(parent: QWidget, title: str, text: str,
                       icon: QMessageBox.Icon = QMessageBox.Icon.Information) -> None:
    box = QMessageBox(icon, title, text, QMessageBox.StandardButton.Ok, parent)
    await run_dialog(box)
