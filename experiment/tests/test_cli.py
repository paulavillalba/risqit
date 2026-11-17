from risqit_exp.__main__ import main


def test_unimplemented_command_reports_increment(capsys):
    assert main(["stats"]) == 2
    assert "incremento 3" in capsys.readouterr().err
