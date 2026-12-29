"""Configuración y rutas: projects.json, carpeta de proyectos, raíz del código, carpeta de memoria y zonas de
escritura. Las variables de entorno se leen al importar (igual que el servidor original)."""
from __future__ import annotations

import errno
import json
import os
import stat
import sys
from pathlib import Path

from ratifact import rutas
from ratifact.vocabulario import VISTAS_V1


# Variables de entorno: solo se leen RATIFACT_*. Si una MEMORIA_PROYECTOS_* está definida y su par RATIFACT_* no,
# se ignora con una sola línea de aviso en el log del servidor (stderr).
_AVISOS_ENTORNO: set[str] = set()


def _entorno(sufijo: str) -> str | None:
    """RATIFACT_<sufijo>. Si solo está MEMORIA_PROYECTOS_<sufijo>, se ignora con un aviso único en stderr."""
    nuevo = os.environ.get(f"RATIFACT_{sufijo}")
    if nuevo:
        return nuevo
    if os.environ.get(f"MEMORIA_PROYECTOS_{sufijo}") and sufijo not in _AVISOS_ENTORNO:
        _AVISOS_ENTORNO.add(sufijo)
        print(f"ratifact: MEMORIA_PROYECTOS_{sufijo} is ignored since 1.1; rename it to RATIFACT_{sufijo}.",
              file=sys.stderr)
    return None


def aviso_config_vieja() -> str | None:
    """Indicación cuando no hay RATIFACT_CONFIG ni config nueva pero existe la anterior a 1.1."""
    if os.environ.get("RATIFACT_CONFIG"):
        return None
    vieja = rutas.config_vieja()
    nueva = rutas.config_nueva()
    if not nueva.is_file() and not nueva.is_symlink() and vieja.is_file():
        return (f"pre-1.1 configuration found at {vieja} (ignored since 1.1): "
                "run `ratifact upgrade` to migrate it")
    return None


def _ruta_config() -> Path:
    """RATIFACT_CONFIG si está definida; si no, ~/.config/ratifact/projects.json."""
    explicita = _entorno("CONFIG")
    if explicita:
        return Path(explicita).expanduser()
    aviso = aviso_config_vieja()
    if aviso and "CONFIG_VIEJA" not in _AVISOS_ENTORNO:
        _AVISOS_ENTORNO.add("CONFIG_VIEJA")
        print(f"ratifact: {aviso}.", file=sys.stderr)
    return rutas.config_nueva()


def _base() -> Path:
    return Path(_entorno("BASE") or Path.home() / "Projects").expanduser().resolve()


CONFIG = _ruta_config()

MEM = ".project"
LIMITE_INDICE = 6000          # caracteres (~1.5k tokens)
LIMITE_LECTURA = 40_000       # caracteres por lectura de documento
# Presupuesto de listar_documentos (ADR-023): si el listado completo lo supera, se resume por niveles.
LIMITE_LISTADO_ENTRADAS = 200
LIMITE_LISTADO_CARACTERES = 8000
EXT_TEXTO = {".md", ".txt", ".json", ".gd", ".py", ".sh", ".cfg", ".tscn", ".csv", ".yaml", ".yml", ".toml",
             ".java", ".kt", ".gradle", ".properties", ".xml", ".sql", ".ts", ".tsx", ".js", ".jsx", ".vue",
             ".html", ".css", ".scss", ".go", ".rs", ".env.example", ".ini"}
# Fuera de git (o si git falla) no se recorren estas carpetas: dependencias y artefactos de compilación.
CARPETAS_IGNORADAS = {".git", ".godot", "node_modules", "target", "build", "dist", "out", ".gradle", ".idea",
                      ".venv", "venv", "__pycache__", ".next", ".nuxt", ".angular", "coverage", ".pytest_cache"}
LIMITE_ARCHIVO_BUSQUEDA = 1_000_000   # bytes: archivos más grandes no se recorren en buscar


class ErrorMemoria(Exception):
    pass


BASE_PROYECTOS = _base()


# ───────────────────────── configuración y rutas ─────────────────────────

def _resolver_config(ruta: Path) -> Path:
    """If `ruta` is a symlink, returns its final real file (following relative and chained links). Raises ErrorMemoria
    on broken, circular or directory symlinks without replacing the link or creating its target."""
    if not ruta.is_symlink():
        return ruta
    objetivo = os.readlink(ruta)
    try:
        destino = ruta.resolve(strict=True)
    except FileNotFoundError:
        final = ruta.resolve(strict=False)
        detalle = (f" → {objetivo} is broken (target {final} does not exist)" if str(final) != objetivo else
                   f" is broken (target {objetivo} does not exist)")
        raise ErrorMemoria(f"Symbolic link {ruta}{detalle}.") from None
    except RuntimeError:
        raise ErrorMemoria(f"Symbolic link {ruta} → {objetivo} is circular (symlink loop).") from None
    except OSError as e:
        if e.errno == errno.ELOOP:
            raise ErrorMemoria(f"Symbolic link {ruta} → {objetivo} is circular (symlink loop).") from None
        raise ErrorMemoria(f"Symbolic link {ruta} → {objetivo} could not be resolved ({e.strerror or e}).") from None
    if destino.is_dir():
        raise ErrorMemoria(f"Symbolic link {ruta} → {objetivo} points to directory {destino}, not a file.")
    return destino


def _escribir_config(ruta: Path, contenido: str | bytes) -> None:
    """Writes projects.json atomically: keeps any symlink by replacing its target, preserves permissions of an
    existing file and uses the system default mode for a new regular file."""
    destino = _resolver_config(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(f".{destino.name}.{os.getpid()}.tmp")
    datos = contenido.encode("utf-8") if isinstance(contenido, str) else contenido
    try:
        if destino.exists():
            modo = stat.S_IMODE(destino.stat().st_mode)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(datos)
                f.flush()
                os.fchmod(f.fileno(), modo)
        else:
            tmp.write_bytes(datos)
        os.replace(tmp, destino)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _proyectos() -> dict:
    destino = _resolver_config(CONFIG)
    if not destino.exists():
        raise ErrorMemoria(f"Configuration file {CONFIG} does not exist.")
    if destino.is_dir():
        raise ErrorMemoria(f"Configuration file {CONFIG} is a directory, not a file.")
    return json.loads(destino.read_text(encoding="utf-8"))


# Claves de cada proyecto en projects.json: se leen en español (v1) y en inglés (ADR-029); si están las dos, gana la
# inglesa. Al escribir se conserva la grafía que ya usa la entrada. El renombrado del archivo es un paso del
# instalador (`ratifact upgrade`), nunca de la migración automática.
CLAVES_CONFIG = {"ruta": "path", "memoria": "memory", "escritura": "writable", "pruebas": "tests",
                 "integraciones": "integrations"}


def _valor(p: dict, clave: str, defecto=None):
    """Valor de `clave` (nombre en español) en la entrada `p` de projects.json, leyendo también la clave inglesa."""
    en = CLAVES_CONFIG[clave]
    return p[en] if en in p else p.get(clave, defecto)


def _clave_escritura(p: dict, clave: str) -> str:
    """Nombre con que se escribe `clave` en la entrada `p`: el que ya tiene; si no tiene ninguno, español solo si la
    entrada ya usa claves en español (una entrada vacía —configuración nueva, T-013— se escribe en inglés)."""
    en = CLAVES_CONFIG[clave]
    if en in p:
        return en
    if clave in p:
        return clave
    return clave if any(k in p for k in CLAVES_CONFIG) and not any(k in p for k in CLAVES_CONFIG.values()) else en


def _sugerencia_nombre(nombre: str, proyectos: dict) -> str | None:
    """Si `nombre` no está registrado pero existe un proyecto equivalente salvo '_'/'-' (p. ej. 'erp-spring-manager'
    vs 'erp_spring_manager'), lo sugiere."""
    def normal(n: str) -> str:
        return n.replace("_", "-")
    for existente in proyectos:
        if existente != nombre and normal(existente) == normal(nombre):
            return existente
    return None


def _pista_nombre(sugerido: str | None, proyectos: dict) -> str:
    return f" Did you mean '{sugerido}'?" if sugerido else f" Available: {', '.join(proyectos)}"


def _raiz(proyecto: str, verificar_existe: bool = True) -> Path:
    proyectos = _proyectos()
    p = proyectos.get(proyecto)
    if not p:
        sugerido = _sugerencia_nombre(proyecto, proyectos)
        raise ErrorMemoria(f"Project '{proyecto}' is not registered.{_pista_nombre(sugerido, proyectos)}")
    raiz = Path(_valor(p, "ruta")).expanduser().resolve()
    if verificar_existe and not raiz.is_dir():
        raise ErrorMemoria(f"The project path does not exist: {raiz}")
    return raiz


def _mem_por_defecto(proyecto: str, base: Path | None = None) -> Path:
    """Memoria de un proyecto sin clave "memory"/"memoria" (ADR-029): <base>/.ratifact/<nombre>; una que todavía vive
    en la ruta por defecto vieja <base>/.memorias/<nombre> se sigue encontrando ahí hasta que `ratifact upgrade` la
    mueve."""
    base = base or BASE_PROYECTOS
    nueva, vieja = base / ".ratifact" / proyecto, base / ".memorias" / proyecto
    return vieja if vieja.exists() and not nueva.exists() else nueva


def _mem(proyecto: str) -> Path:
    """Carpeta de memoria (ADR-010): repo git propio, SIEMPRE fuera del repositorio del código, para que ninguna
    rama ni checkout la afecte. Clave "memoria" de projects.json; si no está, `_mem_por_defecto`.
    No exige que la ruta del código exista: solo se usa aquí para la comparación ADR-010, nunca para leerla."""
    p = _proyectos().get(proyecto) or {}
    mem = (Path(_valor(p, "memoria")).expanduser().resolve() if _valor(p, "memoria")
           else _mem_por_defecto(proyecto))
    raiz = _raiz(proyecto, verificar_existe=False)
    if mem == raiz or raiz in mem.parents:
        raise ErrorMemoria(f"The memory of '{proyecto}' is inside the code repository ({mem}); "
                           f"it would be committed and published with the code. "
                           f"Move it to {BASE_PROYECTOS / '.ratifact' / proyecto} and update projects.json.")
    return mem


def _es_repo(d: Path) -> bool:
    """¿`d` es un repositorio git real? Un `.git` vacío no cuenta: el sandbox de Codex crea `.git`, `.agents` y
    `.codex` vacíos en la carpeta donde se abre para protegerlos, y eso no convierte la carpeta en un repo."""
    g = d / ".git"
    return g.is_file() or (g / "HEAD").exists()


def _repos_de(raiz: Path) -> list[str]:
    """Igual que `_repos`, a partir de una ruta ya resuelta (para no releer projects.json en medio de una
    actualización, p. ej. en actualizar_proyecto cuando `ruta` cambia en la misma llamada)."""
    if _es_repo(raiz):
        return []
    return sorted(d.name for d in raiz.iterdir() if d.is_dir() and _es_repo(d))


def _repos(proyecto: str) -> list[str]:
    """Subcarpetas que son repositorios git, para proyectos de varios repos (p. ej. backend + frontend).
    Vacío si la raíz misma es un repositorio."""
    return _repos_de(_raiz(proyecto))


def _repo_de(ruta: Path, tope: Path) -> Path | None:
    """Repositorio git más cercano que contiene `ruta`, sin salir de `tope`."""
    for d in [ruta, *ruta.parents]:
        if _es_repo(d):
            return d
        if d == tope:
            break
    return None


def _zonas_escritura(proyecto: str) -> list[str]:
    return _valor(_proyectos()[proyecto], "escritura", [MEM, "docs"])


# Vistas generadas: nunca se escriben a mano (también se bloquean los nombres v1 como protección).
VISTAS = {*VISTAS_V1, *VISTAS_V1.values()}


def _ruta_segura(proyecto: str, relativa: str, escribir: bool = False) -> Path:
    """Resuelve una ruta relativa dentro del proyecto; bloquea escapes, .git y zonas no autorizadas.
    Las rutas '.project/...' apuntan siempre a la carpeta de memoria, esté donde esté."""
    raiz = _raiz(proyecto)
    if not relativa or Path(relativa).is_absolute():
        raise ErrorMemoria("The path must be relative to the project root.")
    partes_rel = Path(relativa).parts
    if partes_rel and partes_rel[0] == MEM:
        mem = _mem(proyecto)
        destino = (mem / Path(*partes_rel[1:])) if len(partes_rel) > 1 else mem
        destino = destino.resolve()
        if destino != mem and mem not in destino.parents or ".git" in destino.relative_to(mem).parts:
            raise ErrorMemoria("Path outside the project memory.")
        if escribir and destino.parent == mem and destino.name in VISTAS:
            raise ErrorMemoria(f"{MEM}/{destino.name} is a view: it is regenerated from the records (decisions and "
                               "pending items) and is never written by hand.")
        if escribir and MEM not in _zonas_escritura(proyecto):
            raise ErrorMemoria("Writing to the memory is not allowed.")
        return destino
    destino = (raiz / relativa).resolve()
    if destino != raiz and raiz not in destino.parents:
        raise ErrorMemoria("Path outside the project.")
    partes = destino.relative_to(raiz).parts
    if partes and partes[0] == ".git":
        raise ErrorMemoria("Access to .git is not allowed.")
    if escribir:
        zonas = _zonas_escritura(proyecto)
        en_subrepo = len(partes) > 1 and partes[0] in _repos(proyecto) and partes[1] in zonas
        if not partes or not (partes[0] in zonas or en_subrepo):
            raise ErrorMemoria(f"Writing is only allowed in: {', '.join(zonas)}"
                               + (f" (or <repo>/{zonas[-1]} with repo in {', '.join(_repos(proyecto))})"
                                  if _repos(proyecto) else ""))
    return destino
