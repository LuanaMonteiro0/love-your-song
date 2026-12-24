from __future__ import annotations

import random

from loveyoursong.core.queue import PlayQueue


def make_queue(paths=("a", "b", "c", "d"), start=0, **kwargs) -> PlayQueue:
    return PlayQueue(paths, start, **kwargs)


def test_natural_next_previous_and_bounds() -> None:
    queue = make_queue(start=1)
    assert queue.current == "b"
    assert queue.next() == "c"
    assert queue.next() == "d"
    assert queue.next() is None
    assert queue.current == "d"
    assert queue.previous() == "c"
    assert queue.previous() == "b"
    assert queue.previous() == "a"
    assert queue.previous() is None
    assert queue.current == "a"
    assert queue.has_next() and not queue.has_previous()


def test_repeat_all_wraps_both_ways() -> None:
    queue = make_queue(start=3, repeat="all")
    assert queue.next() == "a"
    assert queue.previous() == "d"
    assert queue.has_next() and queue.has_previous()


def test_repeat_one_only_on_natural_end() -> None:
    queue = make_queue(start=1, repeat="one")
    assert queue.next() == "b"
    assert queue.next(manual=True) == "c"


def test_shuffle_keeps_current_and_visits_everyone() -> None:
    rng = random.Random(7)
    queue = make_queue(start=2, shuffle=True, rng=rng)
    assert queue.current == "c"
    visited = [queue.current]
    while queue.has_next():
        visited.append(queue.next())
    assert sorted(visited) == ["a", "b", "c", "d"]
    assert len(visited) == 4
    assert queue.next() is None


def test_toggle_shuffle_preserves_current_track() -> None:
    rng = random.Random(3)
    queue = make_queue(start=1, rng=rng)
    queue.set_shuffle(True)
    assert queue.current == "b"
    assert sorted(queue.order) == [0, 1, 2, 3]
    queue.set_shuffle(False)
    assert queue.current == "b"
    assert queue.order == [0, 1, 2, 3]
    assert queue.next() == "c"


def test_select_find_and_append_after_shuffle() -> None:
    queue = make_queue(start=0, shuffle=True, rng=random.Random(1))
    assert queue.find("c") >= 0
    assert queue.select("c") is True
    assert queue.current == "c"
    assert queue.select("nao-existe") is False
    queue._items.append("e")  # simula faixa adicionada depois
    queue.select("e")
    assert queue.current == "e"


def test_remove_current_and_others() -> None:
    queue = make_queue(start=1)
    queue.remove("a")
    assert queue.items == ["b", "c", "d"]
    assert queue.current == "b"
    queue.next()
    queue.remove("b")  # remove a anterior; a atual continua
    assert queue.current == "c"
    assert queue.items == ["c", "d"]
    queue.remove("c")  # remove a que estava tocando; passa para a próxima
    assert queue.current == "d"
    assert queue.items == ["d"]
    queue.remove("nao-existe")
    assert queue.count == 1


def test_empty_queue() -> None:
    queue = PlayQueue()
    assert queue.current is None
    assert queue.next() is None
    assert queue.previous() is None
    assert queue.find("a") == -1
    assert queue.select("a") is False
    queue.set_shuffle(True)
    assert queue.current is None
    queue.remove("a")
