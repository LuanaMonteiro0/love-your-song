"""Fila de reprodução: ordem natural, modo aleatório e repetição.

A fila não conhece Qt nem toca áudio — só decide qual caminho vem depois.
"""

from __future__ import annotations

import random
from typing import Iterable, Sequence

from .store import REPEAT_MODES


class PlayQueue:
    def __init__(
        self,
        paths: Iterable[str] = (),
        start_index: int = 0,
        *,
        shuffle: bool = False,
        repeat: str = "off",
        rng: random.Random | None = None,
    ) -> None:
        self._rng = rng or random.Random()
        self._items: list[str] = []
        self._order: list[int] = []
        self._position = -1
        self.repeat = repeat if repeat in REPEAT_MODES else "off"
        self.shuffle = bool(shuffle)
        self.set_items(list(paths), start_index=start_index)

    # -- consultas ---------------------------------------------------------
    @property
    def items(self) -> list[str]:
        return list(self._items)

    @property
    def order(self) -> list[int]:
        return list(self._order)

    @property
    def count(self) -> int:
        return len(self._items)

    @property
    def current(self) -> str | None:
        if 0 <= self._position < len(self._order):
            return self._items[self._order[self._position]]
        return None

    @property
    def current_index(self) -> int:
        if 0 <= self._position < len(self._order):
            return self._order[self._position]
        return -1

    def has_next(self) -> bool:
        if not self._order:
            return False
        if self._position + 1 < len(self._order):
            return True
        return self.repeat == "all" and len(self._order) > 0

    def has_previous(self) -> bool:
        if not self._order:
            return False
        if self._position > 0:
            return True
        return self.repeat == "all"

    # -- montagem ----------------------------------------------------------
    def set_items(self, paths: Sequence[str], start_index: int = 0) -> None:
        """Define a fila; ``start_index`` aponta para a música que já está tocando."""
        self._items = [str(path) for path in paths]
        if not self._items:
            self._order = []
            self._position = -1
            return
        start_index = max(0, min(int(start_index), len(self._items) - 1))
        if self.shuffle:
            others = [index for index in range(len(self._items)) if index != start_index]
            self._rng.shuffle(others)
            self._order = [start_index, *others]
            self._position = 0
        else:
            self._order = list(range(len(self._items)))
            self._position = start_index

    def _apply_shuffle(self) -> None:
        """Monta a ordem aleatória com a música atual primeiro; as demais vêm embaralhadas."""
        current_item = self.current_index
        if not self._items:
            self._order = []
            self._position = -1
            return
        if current_item < 0:
            order = list(range(len(self._items)))
            self._rng.shuffle(order)
            self._order = order
            self._position = 0
            return
        others = [index for index in range(len(self._items)) if index != current_item]
        self._rng.shuffle(others)
        self._order = [current_item, *others]
        self._position = 0

    def set_shuffle(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self.shuffle:
            return
        natural_index = self.current_index
        self.shuffle = enabled
        if enabled:
            self._apply_shuffle()
        else:
            self._order = list(range(len(self._items)))
            self._position = natural_index if natural_index >= 0 else -1

    def set_repeat(self, mode: str) -> None:
        self.repeat = mode if mode in REPEAT_MODES else "off"

    # -- navegação ---------------------------------------------------------
    def next(self, *, manual: bool = False) -> str | None:
        """Próxima música; com repetição ``one`` o fim natural repete a atual."""
        if not self._order:
            return None
        if self.repeat == "one" and not manual:
            return self.current
        if self._position + 1 < len(self._order):
            self._position += 1
            return self.current
        if self.repeat == "all":
            self._position = 0
            return self.current
        return None

    def previous(self) -> str | None:
        """Música anterior; com repetição ``all`` volta ao fim da fila."""
        if not self._order:
            return None
        if self._position > 0:
            self._position -= 1
            return self.current
        if self.repeat == "all":
            self._position = len(self._order) - 1
            return self.current
        return None

    def find(self, path: str) -> int:
        """Posição (na ordem de reprodução) de um caminho, ou ``-1``."""
        try:
            item_index = self._items.index(path)
        except ValueError:
            return -1
        try:
            return self._order.index(item_index)
        except ValueError:
            return -1

    def select(self, path: str) -> bool:
        if not self._order:
            return False
        try:
            item_index = self._items.index(path)
        except ValueError:
            return False
        if item_index not in self._order:
            # Música adicionada depois de a ordem aleatória ter sido montada.
            self._order.append(item_index)
        self._position = self._order.index(item_index)
        return True

    # -- edição da fila ----------------------------------------------------
    def ordered_items(self) -> list[str]:
        """Caminhos na ordem efetiva de reprodução (respeita aleatório)."""
        return [self._items[index] for index in self._order if 0 <= index < len(self._items)]

    def order_index_of(self, path: str) -> int:
        return self.find(path)

    def add_next(self, path: str) -> bool:
        """Coloca ``path`` imediatamente depois da faixa atual (ou inicia a fila vazia)."""
        if self._order and path == self.current:
            return False
        try:
            item_index = self._items.index(path)
        except ValueError:
            self._items.append(path)
            item_index = len(self._items) - 1
        current_item = self.current_index
        if item_index in self._order:
            self._order.remove(item_index)
        if current_item >= 0 and current_item in self._order:
            insert_at = self._order.index(current_item) + 1
        else:
            insert_at = len(self._order) if current_item >= 0 else 0
        insert_at = max(0, min(insert_at, len(self._order)))
        self._order.insert(insert_at, item_index)
        if current_item >= 0 and current_item in self._order:
            self._position = self._order.index(current_item)
        elif self._position < 0 or self._position >= len(self._order):
            self._position = 0
        return True

    def move_key_by(self, path: str, delta: int) -> bool:
        from_pos = self.order_index_of(path)
        if from_pos < 0 or delta == 0:
            return False
        to_pos = max(0, min(len(self._order) - 1, from_pos + int(delta)))
        return self.move_order_position(from_pos, to_pos)

    def move_order_position(self, from_pos: int, to_pos: int) -> bool:
        if (
            not (0 <= from_pos < len(self._order))
            or not (0 <= to_pos < len(self._order))
            or from_pos == to_pos
        ):
            return False
        current_item = self.current_index
        moving = self._order.pop(from_pos)
        to_pos = max(0, min(to_pos, len(self._order)))
        self._order.insert(to_pos, moving)
        if current_item >= 0 and current_item in self._order:
            self._position = self._order.index(current_item)
        return True

    def remove_key(self, path: str) -> bool:
        """Remove uma faixa da fila; a faixa atual não pode ser removida."""
        if path == self.current:
            return False
        before = len(self._items)
        self.remove(path)
        return len(self._items) != before

    def remove(self, path: str) -> None:
        try:
            item_index = self._items.index(path)
        except ValueError:
            return
        playing_item = self.current_index
        del self._items[item_index]
        # Reindexa a ordem depois de remover o item.
        reindexed: list[int] = []
        for index in self._order:
            if index == item_index:
                continue
            reindexed.append(index - 1 if index > item_index else index)
        self._order = reindexed
        if not self._order:
            self._position = -1
        elif playing_item == item_index:
            self._position = min(self._position, len(self._order) - 1)
        else:
            current_item = playing_item - 1 if playing_item > item_index else playing_item
            self._position = self._order.index(current_item) if current_item in self._order else -1
