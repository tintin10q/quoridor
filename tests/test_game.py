import pytest

from game import HORIZONTAL, VERTICAL, Game, IllegalAction, Wall


def place_walls_directly(game: Game, *walls: Wall, placer: int = 0) -> None:
    """Set up a position without spending turns or walls."""
    for wall in walls:
        game.walls[wall] = placer
        game.blocked.update(wall.blocked_edges())


def test_two_player_setup():
    game = Game(2)
    assert game.pawns == [(8, 4), (0, 4)]
    assert game.walls_left == [10, 10]


def test_three_player_setup():
    game = Game(3)
    assert game.pawns == [(8, 4), (4, 0), (0, 4)]
    assert game.walls_left == [7, 7, 7]


def test_three_player_turns_go_bottom_left_top():
    game = Game(3)
    game.move(0, (7, 4))
    assert game.current == 1
    game.move(1, (4, 1))
    assert game.current == 2
    game.move(2, (1, 4))
    assert game.current == 0


def test_three_player_left_seat_wins_on_right_edge():
    game = Game(3, first_player=1)
    game.pawns = [(8, 4), (4, 7), (0, 4)]
    game.move(1, (4, 8))
    assert game.winner == 1


def test_three_player_wall_that_traps_left_player_is_refused():
    game = Game(3)
    # Wall in the left player's pawn on its right and below; a wall above would close the box.
    place_walls_directly(game, Wall(3, 0, VERTICAL), Wall(4, 0, HORIZONTAL))
    closing_wall = Wall(2, 0, HORIZONTAL)
    with pytest.raises(IllegalAction, match="block"):
        game.place_wall(0, closing_wall)


def test_four_player_setup():
    game = Game(4)
    assert game.pawns == [(8, 4), (4, 0), (0, 4), (4, 8)]
    assert game.walls_left == [5, 5, 5, 5]


def test_simple_moves_from_start():
    game = Game(2)
    assert sorted(game.legal_moves(0)) == [(7, 4), (8, 3), (8, 5)]


def test_turns_alternate_and_wrong_turn_is_refused():
    game = Game(2)
    game.move(0, (7, 4))
    with pytest.raises(IllegalAction):
        game.move(0, (6, 4))
    game.move(1, (1, 4))
    assert game.current == 0


def test_wall_blocks_movement():
    game = Game(2)
    place_walls_directly(game, Wall(7, 4, HORIZONTAL))
    assert (7, 4) not in game.legal_moves(0)


def test_straight_jump_over_pawn():
    game = Game(2)
    game.pawns = [(5, 4), (4, 4)]
    assert (3, 4) in game.legal_moves(0)
    assert (4, 4) not in game.legal_moves(0)


def test_diagonal_jump_when_wall_behind_pawn():
    game = Game(2)
    game.pawns = [(5, 4), (4, 4)]
    place_walls_directly(game, Wall(3, 4, HORIZONTAL))
    moves = game.legal_moves(0)
    assert (3, 4) not in moves
    assert (4, 3) in moves
    assert (4, 5) in moves


def test_diagonal_jump_when_board_edge_behind_pawn():
    game = Game(2)
    game.pawns = [(1, 4), (0, 4)]
    moves = game.legal_moves(0)
    assert (0, 3) in moves
    assert (0, 5) in moves


def test_diagonal_jump_respects_side_wall():
    game = Game(2)
    game.pawns = [(5, 4), (4, 4)]
    place_walls_directly(game, Wall(3, 4, HORIZONTAL), Wall(3, 4, VERTICAL))
    moves = game.legal_moves(0)
    assert (4, 5) not in moves
    assert (4, 3) in moves


def test_cannot_jump_two_pawns():
    game = Game(4)
    game.pawns = [(6, 4), (5, 4), (4, 4), (0, 0)]
    moves = game.legal_moves(0)
    assert (4, 4) not in moves
    assert (3, 4) not in moves
    assert (5, 3) in moves and (5, 5) in moves


def test_overlapping_and_crossing_walls_are_refused():
    game = Game(2)
    game.place_wall(0, Wall(3, 3, HORIZONTAL))
    for wall in (Wall(3, 3, HORIZONTAL), Wall(3, 4, HORIZONTAL), Wall(3, 2, HORIZONTAL), Wall(3, 3, VERTICAL)):
        with pytest.raises(IllegalAction):
            game.place_wall(1, wall)
    game.place_wall(1, Wall(3, 5, HORIZONTAL))


def test_wall_that_traps_a_player_is_refused():
    game = Game(2)
    # Wall in the top player's pawn left and right; a wall below would close the box.
    place_walls_directly(game, Wall(0, 3, VERTICAL), Wall(0, 4, VERTICAL))
    game.pawns = [(8, 0), (0, 4)]
    closing_wall = Wall(1, 4, HORIZONTAL)
    with pytest.raises(IllegalAction, match="block"):
        game.place_wall(0, closing_wall)
    assert closing_wall not in game.legal_walls(0)
    assert closing_wall.blocked_edges()[0] not in game.blocked


def test_walls_remember_who_placed_them():
    game = Game(3)
    game.place_wall(0, Wall(3, 3, HORIZONTAL))
    game.place_wall(1, Wall(5, 5, VERTICAL))
    assert game.walls == {Wall(3, 3, HORIZONTAL): 0, Wall(5, 5, VERTICAL): 1}
    assert game.to_dict(viewer=2)["walls"] == [
        {"row": 3, "col": 3, "orientation": HORIZONTAL, "player": 0},
        {"row": 5, "col": 5, "orientation": VERTICAL, "player": 1},
    ]


def test_wall_count_runs_out():
    game = Game(4)
    game.walls_left[0] = 0
    with pytest.raises(IllegalAction, match="no walls"):
        game.place_wall(0, Wall(0, 0, HORIZONTAL))
    assert game.legal_walls(0) == []


def test_reaching_goal_wins_and_ends_game():
    game = Game(4)
    game.pawns = [(1, 4), (4, 0), (8, 8), (4, 8)]
    game.move(0, (0, 4))
    assert game.winner == 0
    with pytest.raises(IllegalAction, match="over"):
        game.move(1, (4, 1))


def test_first_player_option_rotates_start():
    assert Game(4, first_player=2).current == 2
