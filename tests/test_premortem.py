"""T-061 (ADR-075): opción `premortem` por proyecto. Los textos son solo texto: el agente pregunta al registrar,
project_instructions los devuelve con la opción en `on`, ratifact no escribe CLAUDE.md/AGENTS.md."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import crear_repo
from test_install import casa, instalar, maquina, paquete  # noqa: F401  (fixtures)

# Respuestas de update_project de la 1.2.0, en orden, obtenidas ejecutando `main` sobre los mismos dos proyectos.
ACTUALIZACIONES = json.loads(Path(__file__).with_name("actualizaciones_1_2_0.json").read_text(encoding="utf-8"))
# project_instructions de la 1.2.0, obtenido ejecutando `main` (demo: un repo; varios: repos api/ y web/).
FIJO = json.loads(Path(__file__).with_name("instrucciones_1_2_0.json").read_text(encoding="utf-8"))

MARCA = "When we agree on a code change"

TEXTO_CLAUDE = """Before calling `create_task`:
1. Name the operational lessons from the INDEX that apply to this task.
2. Run a pre-mortem with me: "if this task comes back with corrections, it will be because…", with 2 to 4 causes.
3. Turn each cause into a verifiable acceptance criterion or an out-of-scope item. Do not add a new section to the task.
4. Add one line to the task notes, exactly in this form: `Pre-mortem: yes (lessons: …)`."""

TEXTO_ARCHIVOS = """## Task planning (pre-mortem)

Applies only when you are planning a task with me, before `create_task`. It never applies when running `/run-task`, nor to delegated agents: there the specification is already decided.

1. Name the operational lessons from the INDEX that apply to the task.
2. Run a pre-mortem with me: "if this task comes back with corrections, it will be because…", with 2 to 4
   causes. Wait for my answer before creating the task.
3. Turn each cause into a verifiable acceptance criterion or an out-of-scope item.
   Do not add a new section to the task.
4. Add this exact line to the notes: `Pre-mortem: yes (lessons: …)`.
5. Record the task with `create_task` and give me `/run-task T-NNN`. Do not start implementing it
   in the same session unless I ask you to."""

SECCION = ("Pre-mortem: add this section to the same CLAUDE.md/AGENTS.md files, apart from the block above:\n\n"
           f"```\n{TEXTO_ARCHIVOS}\n```\n\n")


def pregunta(nombre: str) -> str:
    return (f"Pre-mortem: not set for `{nombre}` (so it is off). Ask the user whether they want it; do not decide "
            "for them. It is a short planning step before `create_task`: name what could bring the task back with "
            "corrections and turn each cause into an acceptance criterion or an out-of-scope item.\n"
            f'- If they accept: call update_project("{nombre}", premortem="on"). Then do both: give the user the new '
            f'Claude project instructions returned by project_instructions("{nombre}") to paste again (the ones above '
            "were delivered without the pre-mortem), and add the pre-mortem section it returns to the files the user "
            "indicates (ratifact does not edit them).\n"
            f'- If they decline: call update_project("{nombre}", premortem="off").')


def nota_on(nombre: str) -> str:
    return (f'\n\nPre-mortem: now call project_instructions("{nombre}"), have the user paste the Claude project '
            "instructions again, and add the pre-mortem section to the CLAUDE.md/AGENTS.md files they want "
            "(ratifact does not edit those files).")


NOTA_QUITADO = ("\n\nPre-mortem: it was on; the texts already pasted into Claude and into CLAUDE.md/AGENTS.md are not "
                "removed automatically.")


def con_premortem(salida: str) -> str:
    """La salida esperada con la opción en `on`, derivada del texto fijo de la 1.2.0."""
    assert salida.count(MARCA) == 1 and salida.count("3) Once per machine") == 1
    salida = salida.replace(MARCA, f"\n{TEXTO_CLAUDE}\n\n{MARCA}")
    return salida.replace("3) Once per machine", SECCION + "3) Once per machine")


def config(entorno) -> Path:
    return Path(entorno["env"]["RATIFACT_CONFIG"])


def entrada(entorno, nombre: str) -> dict:
    return json.loads(config(entorno).read_text(encoding="utf-8"))[nombre]


def registrar(srv, entorno, nombre="demo", **kwargs) -> str:
    repo = crear_repo(entorno["base"] / nombre / "codigo")
    salida = srv.register_project(name=nombre, path=str(repo), tests="uv run pytest -q", **kwargs)
    assert not salida.startswith("ERROR"), salida
    return salida


def registrar_varios(srv, entorno, **kwargs) -> str:
    for repo, marca in (("api", "pyproject.toml"), ("web", "go.mod")):
        (crear_repo(entorno["base"] / "varios" / repo) / marca).write_text("")
    salida = srv.register_project(name="varios", path=str(entorno["base"] / "varios"), **kwargs)
    assert not salida.startswith("ERROR"), salida
    return salida


# ───────────────────────── textos ─────────────────────────

def test_textos_del_pre_mortem(srv):
    from ratifact import plantillas
    assert plantillas.PREMORTEM_INSTRUCCIONES == TEXTO_CLAUDE
    assert plantillas.PREMORTEM_AGENTES == TEXTO_ARCHIVOS


def test_seccion_de_archivos_solo_al_planificar_y_espera_la_respuesta(srv):
    from ratifact import plantillas
    texto = plantillas.PREMORTEM_AGENTES
    assert texto.splitlines()[0] == "## Task planning (pre-mortem)"
    assert ("Applies only when you are planning a task with me, before `create_task`. It never applies when running "
            "`/run-task`, nor to delegated agents") in texto
    assert "Wait for my answer before creating the task." in texto
    assert "## Project memory (read first)" not in texto


# ───────────────────────── register_project ─────────────────────────

@pytest.mark.parametrize("valor", ["on", "off"])
def test_registrar_con_la_opcion_la_guarda_y_no_pregunta(srv, entorno, valor):
    salida = registrar(srv, entorno, premortem=valor)
    assert entrada(entorno, "demo")["premortem"] == valor
    assert "not set for" not in salida
    assert salida.endswith(srv.project_instructions("demo"))


def test_registrar_sin_la_opcion_no_la_define_y_pregunta_una_vez(srv, entorno):
    salida = registrar(srv, entorno)
    assert "premortem" not in entrada(entorno, "demo")
    assert salida.endswith(f"{FIJO['demo']}\n\n{pregunta('demo')}")
    assert salida.count("Pre-mortem:") == 1


def test_registrar_varios_repositorios(srv, entorno):
    salida = registrar_varios(srv, entorno)
    assert "premortem" not in entrada(entorno, "varios")
    assert salida.endswith(f"{FIJO['varios']}\n\n{pregunta('varios')}")


def test_registrar_varios_repositorios_con_la_opcion(srv, entorno):
    salida = registrar_varios(srv, entorno, premortem="on")
    assert entrada(entorno, "varios")["premortem"] == "on"
    assert salida.endswith(con_premortem(FIJO["varios"]))


@pytest.mark.parametrize("valor", ["yes", "inherit", "true"])
def test_registrar_con_valor_invalido_no_toca_la_configuracion(srv, entorno, valor):
    registrar(srv, entorno, "otro")
    antes = config(entorno).read_bytes()
    repo = crear_repo(entorno["base"] / "demo" / "codigo")
    salida = srv.register_project(name="demo", path=str(repo), premortem=valor)
    assert salida == f"ERROR: Invalid `premortem` '{valor}': use on, off."
    assert config(entorno).read_bytes() == antes
    assert not (entorno["base"] / ".ratifact" / "demo").exists()


def test_recuperar_la_memoria_no_pregunta_y_respeta_lo_guardado(srv, entorno):
    import shutil
    registrar(srv, entorno)
    shutil.rmtree(entorno["base"] / ".ratifact" / "demo")
    salida = srv.register_project(name="demo", path="ignored", premortem="on")
    assert "only the memory was initialized" in salida and salida.endswith(FIJO["demo"])
    assert "premortem" not in entrada(entorno, "demo")


# ───────────────────────── update_project ─────────────────────────

@pytest.mark.parametrize("previo", [None, "off", "on"])
def test_activar_dice_como_colocar_los_textos(srv, entorno, previo):
    registrar(srv, entorno, **({"premortem": previo} if previo else {}))
    salida = srv.update_project(name="demo", premortem="on")
    assert salida == "'demo' updated:\n- premortem: on" + nota_on("demo")
    assert entrada(entorno, "demo")["premortem"] == "on"


@pytest.mark.parametrize("valor", ["off", "inherit"])
@pytest.mark.parametrize("previo, nota", [("on", NOTA_QUITADO), ("off", ""), (None, ""), ("ON", "")])
def test_quitar_avisa_solo_si_estaba_en_on(srv, entorno, previo, nota, valor):
    registrar(srv, entorno)
    if previo:
        datos = json.loads(config(entorno).read_text())
        datos["demo"]["premortem"] = previo          # "ON" escrito a mano no estaba activo
        config(entorno).write_text(json.dumps(datos))
    assert srv.update_project(name="demo", premortem=valor) == f"'demo' updated:\n- premortem: {valor}{nota}"
    assert entrada(entorno, "demo").get("premortem") == (None if valor == "inherit" else "off")


@pytest.mark.parametrize("otra", [{"delegation": "off"}, {"tests": "pytest -q"}])
def test_la_nota_va_al_final_y_no_altera_el_resto(srv, entorno, otra):
    registrar(srv, entorno)
    cambio = ACTUALIZACIONES["demo"][0 if "tests" in otra else 1][1]
    cabeza, _, bloque = cambio.partition("\n\n")
    bloque = f"\n\n{bloque}" if bloque else ""
    for valor, nota in (("on", nota_on("demo")), ("off", NOTA_QUITADO)):
        assert (srv.update_project(name="demo", premortem=valor, **otra)
                == f"{cabeza}\n- premortem: {valor}{bloque}{nota}")


def test_actualizar_varios_repositorios(srv, entorno):
    registrar_varios(srv, entorno)
    assert srv.update_project(name="varios", premortem="on") == "'varios' updated:\n- premortem: on" + nota_on("varios")
    assert entrada(entorno, "varios")["premortem"] == "on"
    assert srv.project_instructions("varios") == con_premortem(FIJO["varios"])
    assert (srv.update_project(name="varios", premortem="inherit")
            == "'varios' updated:\n- premortem: inherit" + NOTA_QUITADO)


@pytest.mark.parametrize("valor", [None, "on"])
def test_actualizar_sin_premortem_responde_como_1_2_0(srv, entorno, valor):
    opcion = {"premortem": valor} if valor else {}
    registrar(srv, entorno, **opcion)
    registrar_varios(srv, entorno, **opcion)
    for nombre, pasos in ACTUALIZACIONES.items():
        for argumentos, esperado in pasos:
            assert srv.update_project(name=nombre, **argumentos) == esperado


@pytest.mark.parametrize("valor", ["yes", "true", "1"])
def test_actualizar_con_valor_invalido_no_toca_la_configuracion(srv, entorno, valor):
    registrar(srv, entorno, premortem="off")
    antes = config(entorno).read_bytes()
    salida = srv.update_project(name="demo", premortem=valor, tests="otro")
    assert salida == f"ERROR: Invalid `premortem` '{valor}': use on, off, inherit."
    assert config(entorno).read_bytes() == antes


# ───────────────────────── la pregunta y las instrucciones ─────────────────────────

def test_la_pregunta_no_aparece_en_ninguna_otra_respuesta(srv, entorno):
    registrar(srv, entorno)
    respuestas = [
        srv.get_context(project="demo"),
        srv.create_task(project="demo", title="Algo", goal="g", acceptance_criteria="c"),
        srv.project_instructions("demo"),
        srv.update_project(name="demo", tests="pytest"),
        srv.update_project(name="demo", delegation="off"),
    ]
    for r in respuestas:
        assert not r.startswith("ERROR"), r
        assert "remortem" not in r
    assert "premortem" not in entrada(entorno, "demo")


@pytest.mark.parametrize("valor", [None, "off", "ON", "yes", True])
def test_sin_on_las_instrucciones_son_las_de_1_2_0(srv, entorno, valor):
    registrar(srv, entorno)
    registrar_varios(srv, entorno)
    if valor is not None:
        datos = json.loads(config(entorno).read_text())
        for nombre in ("demo", "varios"):
            datos[nombre]["premortem"] = valor          # escrito a mano: solo "on" activa
        config(entorno).write_text(json.dumps(datos))
    for nombre in ("demo", "varios"):
        assert srv.project_instructions(nombre).encode() == FIJO[nombre].encode()


def test_con_on_van_los_dos_textos(srv, entorno):
    registrar(srv, entorno)
    srv.update_project(name="demo", premortem="on")
    salida = srv.project_instructions("demo")
    assert salida == con_premortem(FIJO["demo"])
    assert salida.index(TEXTO_CLAUDE) < salida.index(MARCA) < salida.index(TEXTO_ARCHIVOS)


# ───────────────────────── ratifact no escribe en los archivos ─────────────────────────

def _foto(carpeta: Path) -> dict:
    return {str(p.relative_to(carpeta)): p.read_bytes() for p in carpeta.rglob("*") if p.is_file()}


def test_registrar_actualizar_y_pedir_instrucciones_no_escribe_en_el_proyecto(srv, entorno):
    repo = crear_repo(entorno["base"] / "demo" / "codigo")
    (repo / "CLAUDE.md").write_text("# mío\n")
    (repo / "AGENTS.md").write_text("# mío\n")
    antes = _foto(entorno["base"] / "demo")
    assert not srv.register_project(name="demo", path=str(repo), premortem="on").startswith("ERROR")
    for valor in ("off", "on", "inherit", "on"):
        assert not srv.update_project(name="demo", premortem=valor).startswith("ERROR")
    assert TEXTO_ARCHIVOS in srv.project_instructions("demo")
    assert _foto(entorno["base"] / "demo") == antes


# ───────────────────────── ratifact install con la sección ─────────────────────────

@pytest.mark.parametrize("version", ["PLANTILLA_AGENTES_V1", "PLANTILLA_AGENTES_V2", "PLANTILLA_AGENTES_V3"])
def test_install_actualiza_el_bloque_viejo_y_deja_la_seccion(maquina, paquete, capsys, version):
    from ratifact import plantillas
    cola = f"\nTest command: `pytest`\n\n{plantillas.PREMORTEM_AGENTES}\n"
    ruta = maquina["repo"] / "CLAUDE.md"
    ruta.write_text("# Demo\n\n" + getattr(plantillas, version).format(proyecto="demo") + cola)
    codigo, salida = instalar(capsys, paquete, aplicar=True)
    assert codigo == 0, salida
    assert ruta.read_bytes() == ("# Demo\n\n" + plantillas.PLANTILLA_AGENTES.format(proyecto="demo") + cola).encode()


def test_install_con_el_bloque_actual_y_la_seccion_no_propone_ni_avisa(maquina, paquete, capsys):
    from ratifact import plantillas
    ruta = maquina["repo"] / "CLAUDE.md"
    texto = (plantillas.PLANTILLA_AGENTES.format(proyecto="demo") + f"\n\n{plantillas.PREMORTEM_AGENTES}\n").encode()
    (maquina["repo"] / "AGENTS.md").unlink()
    (maquina["otro"] / "AGENTS.md").unlink()
    ruta.write_bytes(texto)
    codigo, plan = instalar(capsys, paquete)
    assert codigo == 0, plan
    assert str(ruta) not in plan and "edited by hand" not in plan
    instalar(capsys, paquete, aplicar=True)
    assert ruta.read_bytes() == texto


# ───────────────────────── doctor ─────────────────────────

def _doctor(tmp_path, extra: dict) -> tuple[list[str], list[str]]:
    from ratifact import doctor
    from ratifact.instalacion import Instalacion, Proyecto
    codigo = tmp_path / "code"
    codigo.mkdir(exist_ok=True)
    inst = Instalacion(config=tmp_path / "cfg", datos={}, base=tmp_path,
                       proyectos=[Proyecto("demo", extra, codigo, tmp_path / "mem", "outside")])
    acciones: list[str] = []
    return doctor._proyectos(SimpleNamespace(inst=inst), acciones), acciones


@pytest.mark.parametrize("valor, linea", [
    ("on", "    premortem: on"),
    ("off", "    premortem: off"),
    ("yes", "    premortem: 'yes' (invalid, treated as off)"),
])
def test_doctor_muestra_la_opcion_junto_a_main_branch(tmp_path, entorno, valor, linea):
    lineas, acciones = _doctor(tmp_path, {"main_branch": "prod", "premortem": valor})
    assert lineas[lineas.index("    main_branch: prod") + 1:] == [linea]
    assert acciones == _doctor(tmp_path, {"main_branch": "prod"})[1]


def test_doctor_sin_la_opcion_no_la_muestra(tmp_path, entorno):
    assert not [l for l in _doctor(tmp_path, {})[0] if "premortem" in l]
    assert [l for l in _doctor(tmp_path, {"premortem": "on"})[0] if "premortem" in l] == ["    premortem: on"]
