"""ratifact: paquete del servidor MCP memoria-proyectos. El punto de entrada es el comando `ratifact` (ratifact.cli).

No importa submódulos: cada uno se importa por separado (sin ciclos) y `ratifact.cli` los carga en orden."""

__version__ = "1.0.13"    # igual que [project].version de pyproject.toml (tests/test_cli.py lo comprueba)
