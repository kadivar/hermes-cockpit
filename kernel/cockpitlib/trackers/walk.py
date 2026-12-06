# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A move to a status no transition reaches from where the ticket is: the shortest way there, found by walking.

A tracker that says what a status leads to only once the ticket is in it (Jira, without a workflow admin's rights)
cannot be asked for its graph. So the walk learns it as it goes: breadth first from the start, it moves the ticket to
the next status on the frontier (by the moves it has already seen, the way back to the start included), reads what that
status leads to, and goes on until one of them is the target. Each move is a real transition, read back by the
tracker's own `take`. The rules:

- A status is a way through only when the tracker categorises it as not started (`new`) or under way
  (`indeterminate`), and at least as far along as the start: a done status, or one with no category, could close,
  release or archive the ticket, and a step back to not started from under way is a move the human would undo. The
  target itself may be any status.
- Never backwards past the start: the walk only ever stands on the start or on a status that passed that rule, so going
  back to leave a dead end ends at the start at the lowest.
- Bounded: a way of at most MOVE_THROUGH_HOPS moves, at most MOVE_THROUGH_TRIES ways on from any one status, and at most
  MOVE_THROUGH_MOVES moves in all, the steps back included.
- Found nothing: the ticket is walked back to the start and the error names every status tried. With no way back from a
  dead end, the error says where the ticket is.
"""

from collections import deque

from ..errors import CockpitError

# How many ways on from one status are tried, each left again if it does not lead on.
MOVE_THROUGH_TRIES = 3
# The longest way a transition may take, the move onto the target included.
MOVE_THROUGH_HOPS = 4
# Every move the search may make, the steps back to leave a dead end included.
MOVE_THROUGH_MOVES = 16
RANK = {"new": 0, "indeterminate": 1}


class NoWay(CockpitError):
    """No way to the target within the bounds; `tried` names the statuses stood on, `at` where the ticket is now."""

    def __init__(self, message, tried=(), at=""):
        super().__init__(message)
        self.tried = list(tried)
        self.at = at


class Walk:
    """One search. `look()` is (the move to the target from where the ticket is, or None; every move it has now);
    `take(row)` makes one move and reads it back, returning what it did; `target_of(row)` and `category_of(row)` read
    a move's status and its category (new, indeterminate, done, or empty)."""

    def __init__(self, start, start_category, moves, look, take, target_of, category_of):
        self.start, self.look, self.take = start, look, take
        self.target_of, self.category_of = target_of, category_of
        self.floor = RANK.get(start_category, len(RANK))
        home = start.lower()
        self.known = {home: moves}  # status → the moves seen there
        self.names = {home: start}
        self.way = {home: []}  # status → the moves from the start, as the search found it
        self.at, self.moved, self.tried, self.passed = home, 0, [], []

    def onward(self, status) -> list:
        """The moves from that status the search may go through, not-started ones first, at most MOVE_THROUGH_TRIES."""
        rows = []
        for row in self.known[status]:
            name, rank = str(self.target_of(row) or ""), RANK.get(self.category_of(row), -1)
            if not name or name.lower() in self.way:
                continue
            if rank < self.floor:
                self.passed.append(name)
                continue
            rows.append(row)
        rows.sort(key=lambda row: RANK[self.category_of(row)])
        return rows[:MOVE_THROUGH_TRIES]

    def route(self, goal) -> list | None:
        """The fewest known moves from where the ticket is to that status, standing only where the search may stand."""
        ways: deque = deque([(self.at, [])])
        seen = {self.at}
        while ways:
            status, rows = ways.popleft()
            if status == goal:
                return rows
            for row in self.known.get(status) or []:
                name = str(self.target_of(row) or "").lower()
                if name in self.way and name not in seen:
                    seen.add(name)
                    ways.append((name, rows + [row]))
        return None

    def go(self, goal) -> bool:
        """Move the ticket to that status by known moves; False when there is no such way or the budget is spent."""
        rows = self.route(goal)
        if rows is None or self.moved + len(rows) > MOVE_THROUGH_MOVES:
            return False
        for row in rows:
            self.take(row)
            self.moved += 1
            self.at = str(self.target_of(row)).lower()
        return True

    def run(self) -> tuple:
        """(the statuses the way goes through, what the last move said, every move made); NoWay when there is none."""
        frontier: deque = deque()
        self._grow(self.start.lower(), frontier)
        while frontier:
            status = frontier.popleft()
            if not self.go(status):
                continue
            self.tried.append(self.names[status])
            hit, moves = self.look()
            if hit is not None:
                said = self.take(hit)
                self.moved += 1
                return [self.target_of(row) for row in self.way[status]], said, self.moved
            self.known[status] = moves
            self._grow(status, frontier)
        self._home()
        raise NoWay("no way", self.tried, self.start)

    def _grow(self, status, frontier) -> None:
        if len(self.way[status]) + 2 > MOVE_THROUGH_HOPS:  # one more status, then the move onto the target
            return
        for row in self.onward(status):
            name = str(self.target_of(row))
            self.names[name.lower()] = name
            self.way[name.lower()] = self.way[status] + [row]
            frontier.append(name.lower())

    def _home(self) -> None:
        if self.at == self.start.lower():
            return
        rows = self.route(self.start.lower())
        if rows is None:
            raise NoWay("no way back", self.tried, self.names.get(self.at, self.at))
        for row in rows:
            self.take(row)
            self.moved += 1
        self.at = self.start.lower()
