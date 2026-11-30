from issue_fix_bot.cli import main


def test_ping_prints_pong(capsys) -> None:
    assert main(["ping"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "pong\n"
    assert captured.err == ""
