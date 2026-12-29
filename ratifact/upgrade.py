"""`ratifact upgrade` (ADR-029): el paso explícito, con los clientes cerrados, que la migración automática no hace.
Sin `--apply` solo muestra el plan; con `--apply`, en orden y con respaldo: (1) migra al esquema v2 las memorias v1
(misma migración de T-010, tag pre-v2); (2) mueve <base>/.memorias/<p> a <base>/.ratifact/<p> (las rutas propias nunca
se mueven); (3) escribe ~/.config/ratifact/projects.json con las claves en inglés y renombra el viejo a
projects.json.bak-v1; (4) regenera DECISIONS.md/OPEN.md; (5) copia el log viejo <repo>/logs/uso.jsonl si el nuevo no
existe. El paso 3 no se planifica si la ruta la eligió RATIFACT_CONFIG y el archivo ya está al día (ADR-080). Aquí
está también la sugerencia para cuando falta la configuración por defecto. Idempotente. La ejecución y la vuelta atrás
están en ratifact.upgrade_aplicar."""
from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ratifact import retirado, rutas
from ratifact.build import RECORDATORIO
from ratifact import config as _cfg
from ratifact.config import CLAVES_CONFIG
from ratifact.esquema import VERSION_ESQUEMA, _inicializada
from ratifact.instalacion import (VIEJA, Instalacion, Proceso, Proyecto, bloqueo_tomado, inventario,
                                  procesos_servidor, separar_procesos, sugerencias_config)
from ratifact.registros import _vistas_en


@dataclass
class Plan:
    inst: Instalacion
    config_nueva: Path
    migrar: list[Proyecto] = field(default_factory=list)
    mover: list[tuple[Proyecto, Path]] = field(default_factory=list)
    config: dict | None = None                       # contenido nuevo de projects.json (None: no hace falta)
    quitar_variable: bool = False                    # el paso 3 renombra el archivo de RATIFACT_CONFIG
    vistas: list[Proyecto] = field(default_factory=list)
    log: tuple[Path, Path] | None = None             # (viejo, nuevo)
    bloqueos: list[str] = field(default_factory=list)
    otros_servidores: list[Proceso] = field(default_factory=list)
    obsoletos: list[retirado.Obsoleto] = field(default_factory=list)   # enlaces del alias retirado (ADR-039)

    @property
    def vacio(self) -> bool:
        return not (self.migrar or self.mover or self.config is not None or self.vistas or self.log or
                    any(o.accion == "remove" for o in self.obsoletos))


def _destino(p: Proyecto, base: Path) -> Path:
    return base / ".ratifact" / p.nombre


def config_en_ingles(inst: Instalacion) -> dict:
    """projects.json con las claves en inglés (si una entrada tiene las dos grafías gana la inglesa) y la memoria de
    las que están en la ruta por defecto vieja apuntando a <base>/.ratifact/<p>. El orden de las claves se conserva."""
    salida = {}
    por_nombre = {p.nombre: p for p in inst.proyectos}
    for nombre, entrada in inst.datos.items():
        if not isinstance(entrada, dict):
            salida[nombre] = entrada
            continue
        nueva: dict = {}
        for clave, valor in entrada.items():
            en = CLAVES_CONFIG.get(clave, clave)
            if en != clave and en in entrada:
                continue
            nueva[en] = valor
        p = por_nombre.get(nombre)
        if p and p.ubicacion == VIEJA:
            nueva["memory"] = str(_destino(p, inst.base))
        salida[nombre] = nueva
    return salida


def _vistas_desactualizadas(mem: Path) -> bool:
    return any(not r.is_file() or r.read_text(encoding="utf-8") != t for r, t in _vistas_en(mem).items())


def respaldo_libre(config: Path) -> Path:
    """projects.json.bak-v1 (or -2, -3… if one already exists as a file or symlink: never overwritten)."""
    destino, n = rutas.respaldo(config), 1
    while destino.exists() or destino.is_symlink():
        n += 1
        destino = config.with_name(f"{rutas.respaldo(config).name}-{n}")
    return destino


def _config_upgrade(config: Path | None) -> Path | None:
    """Sin config explícita ni RATIFACT_CONFIG y sin config nueva, localiza la pre-1.1 vía `rutas.config_vieja()`."""
    if config is not None or os.environ.get("RATIFACT_CONFIG"):
        return config
    nueva, vieja = rutas.config_nueva(), rutas.config_vieja()
    if not nueva.is_file() and not nueva.is_symlink() and (vieja.is_file() or vieja.is_symlink()):
        return vieja
    return None


def planificar(config: Path | None = None, base: Path | None = None,
               procesos: Callable[[], list[Proceso]] = procesos_servidor, log_viejo: Path | None = None) -> Plan:
    """Calcula qué haría --apply y qué lo impediría, sin escribir nada."""
    inst = inventario(_config_upgrade(config), base)
    plan = Plan(inst, rutas.config_nueva())
    for p in inst.proyectos:
        if p.error:
            plan.bloqueos.append(f"{p.nombre}: {p.error}")
        elif p.version is not None and p.version > VERSION_ESQUEMA:
            plan.bloqueos.append(f"{p.nombre}: memory schema v{p.version} is newer than this ratifact "
                                 f"(v{VERSION_ESQUEMA}); update ratifact first.")
        elif p.version is not None and p.version < VERSION_ESQUEMA:
            plan.migrar.append(p)
        elif p.version == VERSION_ESQUEMA and _vistas_desactualizadas(p.mem):
            plan.vistas.append(p)
        if p.ubicacion == VIEJA and p.existe:
            plan.mover.append((p, _destino(p, inst.base)))
            if _destino(p, inst.base).exists():
                plan.bloqueos.append(f"{p.nombre}: {_destino(p, inst.base)} already exists; move it aside by hand.")
    nueva = config_en_ingles(inst)
    fuera = inst.config.resolve() != plan.config_nueva.resolve()
    elegida = fuera and bool(os.environ.get("RATIFACT_CONFIG"))
    # Al día y elegida con RATIFACT_CONFIG: se queda donde está. La pre-1.1 (sin variable) el servidor no la lee: migra.
    if nueva != inst.datos or (fuera and not elegida):
        plan.config = nueva
        plan.quitar_variable = elegida
        if (plan.config_nueva.exists() or plan.config_nueva.is_symlink()) and fuera:
            plan.bloqueos.append(f"{plan.config_nueva} already exists but the configuration in use is {inst.config} "
                                 "(set by RATIFACT_CONFIG); merge them by hand.")
    viejo, nuevo = log_viejo or rutas.log_viejo(), rutas.log_por_defecto()
    if viejo and viejo.is_file() and not nuevo.exists() and viejo.resolve() != nuevo.resolve():
        plan.log = (viejo, nuevo)
    plan.obsoletos = retirado.planificar_obsoletos(Path.home())
    if not plan.vacio and not solo_enlaces_obsoletos(plan):
        _bloqueos(plan, procesos())
    return plan


def solo_enlaces_obsoletos(plan: Plan) -> bool:
    """True iff the only pending thing is removing stale skill links: no memory, config or log step and no block
    already found. Only then `upgrade` does not need the clients closed (it touches no memory)."""
    return (any(o.accion == "remove" for o in plan.obsoletos) and not plan.bloqueos and
            not (plan.migrar or plan.mover or plan.config is not None or plan.vistas or plan.log))


def _bloqueos(plan: Plan, procesos: list[Proceso]) -> None:
    """(a) servidores en marcha con esta configuración y .lock tomados; (b) memorias con cambios sin commit."""
    propios, plan.otros_servidores = separar_procesos(procesos, plan.inst.config)
    for pr in propios:
        plan.bloqueos.append(f"server running: pid {pr.pid} ({pr.comando[:120]}); close every client first.")
    for p in plan.inst.proyectos:
        if p.existe and bloqueo_tomado(p.mem):
            plan.bloqueos.append(f"{p.nombre}: {p.mem / '.lock'} is held by another process; close every client "
                                 "first.")
        if p.existe and _inicializada(p.mem) and not p.limpio:
            plan.bloqueos.append(f"{p.nombre}: memory {p.mem}: {p.git}; commit or discard first.")


def aviso_variable(plan: Plan, cola: str) -> str:
    return ("remove RATIFACT_CONFIG from every client and from your terminal (`unset RATIFACT_CONFIG`): it points at "
            f"{plan.inst.config}, which {cola}")


def _comando_aplicar(plan: Plan) -> str:
    """Con RATIFACT_CONFIG fuera de la ruta por defecto el comando la lleva: pudo definirse solo para el anterior."""
    config = plan.inst.config
    if not os.environ.get("RATIFACT_CONFIG") or config.resolve() == plan.config_nueva.resolve():
        return "ratifact upgrade --apply"
    return f"RATIFACT_CONFIG={shlex.quote(str(config))} ratifact upgrade --apply"


def _estado_sugerido(config: Path) -> str:
    """Qué hacer con un projects.json encontrado, según lo que upgrade haría con sus claves y memorias."""
    try:
        inst = inventario(config)
        al_dia = config_en_ingles(inst) == inst.datos
    except _cfg.ErrorMemoria as e:
        return f"{str(e).rstrip('.')}: fix it before using it"
    except Exception as e:      # una sugerencia nunca hace fallar al comando que la muestra
        return f"{config} could not be read ({type(e).__name__}: {e}): fix it before using it"
    citada = shlex.quote(str(config))
    if not al_dia:
        return (f"{config} is from an older version: review the plan with "
                f"`RATIFACT_CONFIG={citada} ratifact upgrade`")
    return (f"{config} is up to date: use it with `export RATIFACT_CONFIG={citada}` in your terminal, and set "
            f"RATIFACT_CONFIG={config} in the environment of every client")


def mensaje_sugerencia(candidatas: list[Path]) -> str:
    """Qué hacer con cada configuración encontrada (vacío si no hay ninguna)."""
    if not candidatas:
        return ""
    elegir = " (choose one)" if len(candidatas) > 1 else ""
    return (f"the default configuration {rutas.config_nueva()} does not exist, but a projects.json is in use "
            f"(running servers or next to the source install){elegir}: "
            + "; ".join(_estado_sugerido(c) for c in candidatas))


def describir(plan: Plan) -> list[str]:
    """Líneas del plan, en el orden en que --apply lo ejecuta."""
    lineas = []
    for p in plan.migrar:
        lineas.append(f"1. migrate {p.nombre} ({p.mem}) from schema v{p.version} to v{VERSION_ESQUEMA} "
                      "(backup tag pre-v2)")
    for p, destino in plan.mover:
        lineas.append(f"2. move {p.nombre}: {p.mem} → {destino}")
    for p in plan.inst.proyectos:
        if p.ubicacion != VIEJA and p.existe and plan.config is not None:
            lineas.append(f"2. keep {p.nombre} at {p.mem} ({p.ubicacion})")
    if plan.config is not None:
        bak = respaldo_libre(plan.inst.config)
        if plan.inst.config.resolve() != plan.config_nueva.resolve():
            ren = (f"rename symlink {plan.inst.config} to {bak.name} (target untouched)"
                   if plan.inst.config.is_symlink() else f"rename {plan.inst.config} to {bak.name}")
            lineas.append(f"3. write {plan.config_nueva} with English keys; {ren}")
        else:
            lineas.append(f"3. rewrite {plan.config_nueva} with English keys (copy kept as {bak.name})")
    if plan.quitar_variable:
        lineas.append(f"3. {aviso_variable(plan, 'step 3 renames')}")
    for p in plan.vistas:
        lineas.append(f"4. regenerate DECISIONS.md/OPEN.md of {p.nombre}")
    if plan.log:
        lineas.append(f"5. copy the usage log {plan.log[0]} → {plan.log[1]}")
    lineas += [f"6. {o.describir()}" for o in plan.obsoletos if o.accion == "remove"]
    lineas += [f"Note: {o.describir()}" for o in plan.obsoletos if o.accion == "skip"]
    return lineas


def main(aplicar: bool = False, procesos: Callable[[], list[Proceso]] = procesos_servidor,
         log_viejo: Path | None = None, origen: Path | None = None) -> int:
    from ratifact.upgrade_aplicar import ErrorUpgrade, ejecutar
    try:
        plan = planificar(procesos=procesos, log_viejo=log_viejo)
    except _cfg.ErrorMemoria as e:
        print(f"ratifact upgrade: {e}")
        sugerencia = mensaje_sugerencia(sugerencias_config(procesos(), origen or rutas.origen()))
        if sugerencia:
            print(f"Hint: {sugerencia}.")
        return 1
    print(f"Configuration: {plan.inst.config}")
    configs = sorted({str(p.config) for p in plan.otros_servidores})
    if configs:
        n = len(plan.otros_servidores)
        print(f"Ignored: {n} server process{'es' if n != 1 else ''} using another configuration "
              f"({', '.join(configs)}; pids {', '.join(str(p.pid) for p in plan.otros_servidores)})")
    if plan.vacio:
        for o in plan.obsoletos:
            print(f"Note: {o.describir()}")
        print("Nothing to do: everything is already upgraded.")
        return 0
    abortado = aplicar and bool(plan.bloqueos)
    print("Aborted — nothing was changed:" if abortado else "Applying:" if aplicar else "Plan:")
    for linea in describir(plan):
        print(f"  {linea}")
    if plan.bloqueos:
        print("Reasons:" if aplicar else "--apply would abort:")
        for b in plan.bloqueos:
            print(f"  - {b}")
        return 1
    if not aplicar:
        print(f"Dry run: nothing was changed. Close every client and run `{_comando_aplicar(plan)}`.")
        return 0
    try:
        resumen = ejecutar(plan)
    except ErrorUpgrade as e:
        print(f"Upgrade failed: {e}")
        return 1
    print("Done:")
    for linea in resumen:
        print(f"  {linea}")
    print(RECORDATORIO)
    return 0
