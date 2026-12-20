"""Native Windows: the CLI stops early with one clear line instead of `ImportError: fcntl` (T-048)."""
import sys

import pytest

from ratifact import cli

SUBCOMANDOS = [["serve"], ["install"], ["upgrade"], ["doctor"], ["report"], ["web"]]


@pytest.fixture
def windows_sin_fcntl(monkeypatch):
    """Simulates win32 where `import fcntl` fails; modules that import it are forced to be re-imported."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "fcntl", None)
    for nombre in ("esquema", "instalacion", "upgrade_aplicar", "instalar", "doctor", "upgrade", "app",
                   "panel_datos", "panel_servidor"):
        monkeypatch.delitem(sys.modules, f"ratifact.{nombre}", raising=False)


MENSAJE = ("ratifact: native Windows is not supported yet; ratifact works on Linux, macOS and inside WSL on Windows, "
           "so install it inside WSL (see the Supported platforms section of the README).")


@pytest.mark.parametrize("argv", SUBCOMANDOS)
def test_windows_subcomando_termina_con_mensaje(windows_sin_fcntl, capsys, argv):
    with pytest.raises(SystemExit) as e:
        cli.main(argv)
    assert e.value.code not in (0, None)
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1
    assert (err.strip() == MENSAJE)


def test_windows_version_y_help_siguen_funcionando(windows_sin_fcntl, capsys):
    for flag in ("--version", "--help"):
        with pytest.raises(SystemExit) as e:
            cli.main([flag])
        assert e.value.code == 0
    assert "ratifact" in capsys.readouterr().out


def test_linux_no_cambia(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert cli._plataforma_no_soportada() is None
