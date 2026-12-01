from server import DEFAULT_COLORS, clean_profile


def test_profile_keeps_valid_choices():
    name, color, image = clean_profile({"name": " Ada ", "color": "#ABCDEF", "image": "https://x.test/a.png"}, 0, set())
    assert (name, color, image) == ("Ada", "#abcdef", "https://x.test/a.png")


def test_profile_falls_back_for_bad_input():
    name, color, image = clean_profile({"name": "", "color": "red", "image": "javascript:alert(1)"}, 2, set())
    assert (name, color, image) == ("Player 3", DEFAULT_COLORS[0], None)


def test_profile_avoids_colour_already_taken():
    _, color, _ = clean_profile({"color": "#e63946"}, 1, {"#e63946"})
    assert color == DEFAULT_COLORS[1]
