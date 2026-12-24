from hubd.model import Project, looks


def project(**fields) -> Project:
    return Project(name="p", model="sonnet", merge="auto", **fields)


def test_default_is_the_rule_the_web_had():
    ids = ["sprint-hub", "demo", "deep", "de"]
    assert looks({i: project() for i in ids}) == {
        "de": ("b", "de"),
        "deep": ("g", "dee"),
        "demo": ("m", "dem"),
        "sprint-hub": ("y", "sh"),
    }


def test_seventh_project_takes_the_first_colour_again():
    assert looks({f"p{i}": project() for i in range(7)})["p6"][0] == "b"


def test_set_values_win_and_a_default_does_not_reuse_a_set_name():
    shown = looks({"alpha": project(), "beta": project(color="r", short="Al")})
    assert shown == {"alpha": ("b", "alp"), "beta": ("r", "Al")}


def test_unknown_values_fall_back():
    p = project(color="pink", short="abc")
    assert (p.color, p.short) == (None, None)
    assert project(short=True).short is None  # YAML reads `short: on` as a bool
    assert looks({"demo": p}) == {"demo": ("b", "de")}
