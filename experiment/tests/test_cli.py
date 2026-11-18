from risqit_exp.__main__ import COMMANDS, PENDING


def test_every_command_of_the_spec_is_implemented():
    assert not PENDING
    assert {"stats", "report", "grid", "prepare", "grid-smoke"} <= set(COMMANDS)
