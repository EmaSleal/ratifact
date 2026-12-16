"""Native Windows: the CLI stops early with one clear line instead of `ImportError: fcntl` (T-048)."""
import sys

import pytest

from ratifact import cli

SUBCOMANDOS = [["serve"], ["install"], ["upgrade"], ["doctor"], ["report"]]


@pytest.fixture
def windows_sin_fcntl(monkeypatch):
    """Simulates win32 where `import fcntl` fails; modules that import it are forced to be re-imported."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "fcntl", None)
    for nombre in ("esquema", "instalacion", "upgrade_aplicar", "instalar", "doctor", "upgrade", "app"):
        monkeypatch.delitem(sys.modules, f"ratifact.{nombre}", raising=False)


@pytest.mark.parametrize("argv", SUBCOMANDOS)
def test_windows_subcomando_termina_con_mensaje(windows_sin_fcntl, capsys, argv):
    with pytest.raises(SystemExit) as e:
        cli.main(argv)
    assert e.value.code not in (0, None)
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1
    assert "native Windows is not supported yet" in err and "Linux and macOS" in err and "README" in err


def test_windows_version_y_help_siguen_funcionando(windows_sin_fcntl, capsys):
    for flag in ("--version", "--help"):
        with pytest.raises(SystemExit) as e:
            cli.main([flag])
        assert e.value.code == 0
    assert "ratifact" in capsys.readouterr().out


def test_linux_no_cambia(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert cli._plataforma_no_soportada() is None
