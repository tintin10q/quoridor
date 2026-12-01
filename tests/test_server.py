import pytest

from server import DEFAULT_COLORS, ClientError, clean_profile, create_room, rooms


def test_profile_keeps_valid_choices():
    name, color, image = clean_profile({"name": " Ada ", "color": "#ABCDEF", "image": "https://x.test/a.png"}, 0, set())
    assert (name, color, image) == ("Ada", "#abcdef", "https://x.test/a.png")


def test_profile_falls_back_for_bad_input():
    name, color, image = clean_profile({"name": "", "color": "red", "image": "javascript:alert(1)"}, 2, set())
    assert (name, color, image) == ("Player 3", DEFAULT_COLORS[0], None)


def test_profile_avoids_colour_already_taken():
    _, color, _ = clean_profile({"color": "#e63946"}, 1, {"#e63946"})
    assert color == DEFAULT_COLORS[1]


@pytest.mark.parametrize("player_count", [2, 3, 4])
def test_rooms_can_be_made_for_two_three_or_four(player_count):
    room = create_room({"player_count": player_count})
    assert rooms[room.code].player_count == player_count
    del rooms[room.code]


@pytest.mark.parametrize("player_count", [1, 5, "3", None])
def test_other_player_counts_are_refused(player_count):
    with pytest.raises(ClientError):
        create_room({"player_count": player_count})
