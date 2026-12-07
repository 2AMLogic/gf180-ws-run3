"""Hooks at which a measurement script's instruments follow the board."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .client import Board


class InstrumentHooks:
    """Calls at the board state changes where a bench instrument must follow.

    Subclass and override to step an SMU or a bench supply with the board, for example to
    program a source limit before a program path is armed. Every method receives the
    :class:`~wsboard.client.Board` and returns nothing; the defaults do nothing.

    A USB disconnect puts the board into its safe state inside the firmware, with no host
    code running; a script learns of it when its next command fails to reach the board.
    """

    def before_power_up(self, board: Board) -> None:
        pass

    def after_power_up(self, board: Board) -> None:
        pass

    def before_power_down(self, board: Board) -> None:
        pass

    def after_power_down(self, board: Board) -> None:
        pass

    def before_safe(self, board: Board) -> None:
        pass

    def after_safe(self, board: Board) -> None:
        pass

    def before_hv_arm(self, board: Board, path: str) -> None:
        pass

    def after_hv_arm(self, board: Board, path: str) -> None:
        pass

    def before_hv_disarm(self, board: Board, path: str) -> None:
        pass

    def after_hv_disarm(self, board: Board, path: str) -> None:
        pass
