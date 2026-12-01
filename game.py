"""Quoridor rules for 2, 3 and 4 players, following the official rulebook.

The rulebook has no 3-player variant. Ours uses the 4-player rules with 7 walls
each and the right-hand seat left empty.

Cells are (row, col) tuples on a 9x9 board, row 0 at the top.
A wall is anchored at the intersection below and to the right of cell (row, col)
and is two cells long:
  - a horizontal wall at (r, c) separates rows r and r+1 for columns c and c+1;
  - a vertical wall at (r, c) separates columns c and c+1 for rows r and r+1.
"""

from collections import deque
from dataclasses import dataclass

BOARD_SIZE = 9
WALL_GRID_SIZE = BOARD_SIZE - 1
HORIZONTAL = "h"
VERTICAL = "v"

Cell = tuple[int, int]

UP = (-1, 0)
DOWN = (1, 0)
LEFT = (0, -1)
RIGHT = (0, 1)
DIRECTIONS = (UP, DOWN, LEFT, RIGHT)

ROW_AXIS = 0
COL_AXIS = 1


@dataclass(frozen=True)
class Seat:
    start: Cell
    goal_axis: int
    goal_value: int

    def has_reached_goal(self, cell: Cell) -> bool:
        return cell[self.goal_axis] == self.goal_value


# Seats are listed in turn order. With 3 or 4 players the turn passes clockwise:
# bottom, left, top, right.
SEATS_BY_PLAYER_COUNT = {
    2: (
        Seat(start=(8, 4), goal_axis=ROW_AXIS, goal_value=0),
        Seat(start=(0, 4), goal_axis=ROW_AXIS, goal_value=8),
    ),
    3: (
        Seat(start=(8, 4), goal_axis=ROW_AXIS, goal_value=0),
        Seat(start=(4, 0), goal_axis=COL_AXIS, goal_value=8),
        Seat(start=(0, 4), goal_axis=ROW_AXIS, goal_value=8),
    ),
    4: (
        Seat(start=(8, 4), goal_axis=ROW_AXIS, goal_value=0),
        Seat(start=(4, 0), goal_axis=COL_AXIS, goal_value=8),
        Seat(start=(0, 4), goal_axis=ROW_AXIS, goal_value=8),
        Seat(start=(4, 8), goal_axis=COL_AXIS, goal_value=0),
    ),
}

WALLS_PER_PLAYER = {2: 10, 3: 7, 4: 5}


class IllegalAction(Exception):
    """A player tried something the rules do not allow. The message is shown to them."""


@dataclass(frozen=True)
class Wall:
    row: int
    col: int
    orientation: str

    def blocked_edges(self) -> tuple[frozenset[Cell], frozenset[Cell]]:
        r, c = self.row, self.col
        if self.orientation == HORIZONTAL:
            return frozenset({(r, c), (r + 1, c)}), frozenset({(r, c + 1), (r + 1, c + 1)})
        return frozenset({(r, c), (r, c + 1)}), frozenset({(r + 1, c), (r + 1, c + 1)})

    def conflicting_walls(self) -> tuple["Wall", ...]:
        """Walls that would overlap or cross this one."""
        r, c = self.row, self.col
        crossing = Wall(r, c, VERTICAL if self.orientation == HORIZONTAL else HORIZONTAL)
        if self.orientation == HORIZONTAL:
            overlapping = (Wall(r, c - 1, HORIZONTAL), Wall(r, c + 1, HORIZONTAL))
        else:
            overlapping = (Wall(r - 1, c, VERTICAL), Wall(r + 1, c, VERTICAL))
        return (self, crossing, *overlapping)


ALL_WALLS = tuple(
    Wall(row, col, orientation)
    for row in range(WALL_GRID_SIZE)
    for col in range(WALL_GRID_SIZE)
    for orientation in (HORIZONTAL, VERTICAL)
)


def step(cell: Cell, direction: Cell) -> Cell:
    return cell[0] + direction[0], cell[1] + direction[1]


def is_on_board(cell: Cell) -> bool:
    row, col = cell
    return 0 <= row < BOARD_SIZE and 0 <= col < BOARD_SIZE


def perpendicular(direction: Cell) -> tuple[Cell, Cell]:
    is_vertical_direction = direction in (UP, DOWN)
    return (LEFT, RIGHT) if is_vertical_direction else (UP, DOWN)


class Game:
    def __init__(self, player_count: int, first_player: int = 0):
        assert player_count in SEATS_BY_PLAYER_COUNT, player_count
        assert 0 <= first_player < player_count, first_player
        self.player_count = player_count
        self.seats = SEATS_BY_PLAYER_COUNT[player_count]
        self.pawns: list[Cell] = [seat.start for seat in self.seats]
        self.walls_left = [WALLS_PER_PLAYER[player_count]] * player_count
        self.walls: dict[Wall, int] = {}  # each placed wall maps to the seat that placed it
        self.blocked: set[frozenset[Cell]] = set()
        self.current = first_player
        self.winner: int | None = None

    # ----- queries -----

    def can_step(self, origin: Cell, target: Cell) -> bool:
        """True when nothing but pawns stands between two adjacent cells."""
        is_blocked_by_wall = frozenset({origin, target}) in self.blocked
        return is_on_board(target) and not is_blocked_by_wall

    def is_free(self, cell: Cell) -> bool:
        return cell not in self.pawns

    def legal_moves(self, player: int) -> list[Cell]:
        pawn = self.pawns[player]
        moves: list[Cell] = []
        for direction in DIRECTIONS:
            neighbor = step(pawn, direction)
            if not self.can_step(pawn, neighbor):
                continue
            if self.is_free(neighbor):
                moves.append(neighbor)
                continue

            behind = step(neighbor, direction)
            can_jump_straight = self.can_step(neighbor, behind) and self.is_free(behind)
            if can_jump_straight:
                moves.append(behind)
                continue

            for side in perpendicular(direction):
                diagonal = step(neighbor, side)
                can_jump_diagonally = self.can_step(neighbor, diagonal) and self.is_free(diagonal)
                if can_jump_diagonally:
                    moves.append(diagonal)
        return moves

    def has_path_to_goal(self, player: int) -> bool:
        seat = self.seats[player]
        start = self.pawns[player]
        seen = {start}
        queue = deque([start])
        while queue:
            cell = queue.popleft()
            if seat.has_reached_goal(cell):
                return True
            for direction in DIRECTIONS:
                neighbor = step(cell, direction)
                is_unvisited_and_reachable = neighbor not in seen and self.can_step(cell, neighbor)
                if is_unvisited_and_reachable:
                    seen.add(neighbor)
                    queue.append(neighbor)
        return False

    def wall_problem(self, wall: Wall) -> str | None:
        """Why this wall cannot be placed right now, or None when it can."""
        is_inside_grid = 0 <= wall.row < WALL_GRID_SIZE and 0 <= wall.col < WALL_GRID_SIZE
        if not is_inside_grid or wall.orientation not in (HORIZONTAL, VERTICAL):
            return "That is not a wall position."
        has_conflict = any(other in self.walls for other in wall.conflicting_walls())
        if has_conflict:
            return "That wall overlaps another wall."

        new_edges = wall.blocked_edges()
        self.blocked.update(new_edges)
        try:
            everyone_can_finish = all(self.has_path_to_goal(p) for p in range(self.player_count))
        finally:
            self.blocked.difference_update(new_edges)
        if not everyone_can_finish:
            return "That wall would block a player from reaching their goal."
        return None

    def legal_walls(self, player: int) -> list[Wall]:
        if not self.walls_left[player]:
            return []
        return [wall for wall in ALL_WALLS if self.wall_problem(wall) is None]

    # ----- actions -----

    def check_turn(self, player: int) -> None:
        if self.winner is not None:
            raise IllegalAction("The game is over.")
        if player != self.current:
            raise IllegalAction("It is not your turn.")

    def move(self, player: int, target: Cell) -> None:
        self.check_turn(player)
        if target not in self.legal_moves(player):
            raise IllegalAction("You cannot move there.")
        self.pawns[player] = target
        if self.seats[player].has_reached_goal(target):
            self.winner = player
            return
        self.end_turn()

    def place_wall(self, player: int, wall: Wall) -> None:
        self.check_turn(player)
        if not self.walls_left[player]:
            raise IllegalAction("You have no walls left.")
        if (problem := self.wall_problem(wall)) is not None:
            raise IllegalAction(problem)
        self.walls[wall] = player
        self.blocked.update(wall.blocked_edges())
        self.walls_left[player] -= 1
        self.end_turn()

    def end_turn(self) -> None:
        self.current = (self.current + 1) % self.player_count

    # ----- serialization -----

    def to_dict(self, viewer: int | None) -> dict:
        is_viewers_turn = viewer == self.current and self.winner is None
        return {
            "pawns": [list(cell) for cell in self.pawns],
            "goals": [{"axis": s.goal_axis, "value": s.goal_value} for s in self.seats],
            "walls": [{**wall_to_dict(wall), "player": placer} for wall, placer in self.walls.items()],
            "walls_left": self.walls_left,
            "walls_per_player": WALLS_PER_PLAYER[self.player_count],
            "current": self.current,
            "winner": self.winner,
            "legal_moves": [list(cell) for cell in self.legal_moves(viewer)] if is_viewers_turn else [],
            "legal_walls": [wall_to_dict(wall) for wall in self.legal_walls(viewer)] if is_viewers_turn else [],
        }


def wall_to_dict(wall: Wall) -> dict:
    return {"row": wall.row, "col": wall.col, "orientation": wall.orientation}
