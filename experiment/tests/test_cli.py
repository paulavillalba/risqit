from risqit_exp.__main__ import main


def test_unimplemented_command_reports_increment(capsys):
    assert main(["prepare"]) == 2
    assert "incremento 1" in capsys.readouterr().err
