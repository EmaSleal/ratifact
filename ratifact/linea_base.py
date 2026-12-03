"""Configuración de rama principal (`main_branch`) y línea base del trinquete de tamaño (`size_baseline`), y
comparación de la línea base en `update_task(..., 'in_review')` usando git sin tocar el árbol de trabajo."""
from __future__ import annotations

import difflib
import re
import subprocess
from pathlib import Path

from ratifact.config import ErrorMemoria, _es_repo, _proyectos, _raiz

CLAVE_RAMA = "main_branch"
CLAVE_BASE = "size_baseline"
HEREDAR = "inherit"
RAMAS_PRINCIPALES = ("main", "master")

_CARACTERES_RAMA_INVALIDOS = re.compile(r"[\s~^:?*\[\\\x00-\x1f\x7f]")
_ENTERO_NO_NEG = re.compile(r"\d+")


# ───────────────────────── validación y configuración por repo ─────────────────────────

def validar_rama(valor: str) -> str:
    """Valida `main_branch`: nombre de rama git válido (sin espacios ni `..`) o 'inherit'."""
    v = (valor or "").strip()
    if v.lower() == HEREDAR:
        return HEREDAR
    segmentos = v.split("/")
    invalida = (
        not v
        or v == "@"
        or v.startswith(("-", "/", "."))
        or v.endswith(("/", "."))
        or ".." in v
        or "@{" in v
        or "//" in v
        or bool(_CARACTERES_RAMA_INVALIDOS.search(v))
        or any(not s or s.startswith(".") or s.endswith(".lock") for s in segmentos)
    )
    if invalida:
        raise ErrorMemoria(
            f"Invalid `{CLAVE_RAMA}` {v!r}: must be a valid git branch name (no spaces or '..'), or '{HEREDAR}'."
        )
    return v


def validar_ruta_base(valor: str) -> str:
    """Valida `size_baseline`: ruta relativa sin `..` ni comodines, o 'inherit'."""
    v = (valor or "").strip()
    if v.lower() == HEREDAR:
        return HEREDAR
    partes = Path(v).parts if v else ()
    invalida = (
        not v
        or v.startswith(("/", "\\", "~"))
        or v.endswith(("/", "\\"))
        or "\\" in v
        or Path(v).is_absolute()
        or ".." in partes
        or partes in ((), (".",))
        or any(c in v for c in "*?[]{}\n\r\x00")
    )
    if invalida:
        raise ErrorMemoria(
            f"Invalid `{CLAVE_BASE}` {v!r}: must be a relative path without '..' or wildcards, or '{HEREDAR}'."
        )
    return Path(v).as_posix()


def opcion_repo(entrada: dict, clave: str, repo: str = "") -> str:
    """Lee una opción por proyecto (str) o por repositorio (dict[repo, str]) de una entrada de projects.json."""
    val = entrada.get(clave)
    if isinstance(val, dict):
        elegido = val.get(repo, "") if repo else ""
        return elegido.strip() if isinstance(elegido, str) else ""
    return val.strip() if isinstance(val, str) else ""


def aplicar_opcion_repo(entrada: dict, clave: str, valor: str, repo: str = "") -> str:
    """Guarda o quita (`inherit`) una opción por proyecto o por repositorio; devuelve el texto del cambio."""
    etiqueta = f"{clave} (`{repo}/`)" if repo else clave
    if repo:
        actual = dict(entrada[clave]) if isinstance(entrada.get(clave), dict) else {}
        if valor == HEREDAR:
            actual.pop(repo, None)
        else:
            actual[repo] = valor
        if actual:
            entrada[clave] = actual
        else:
            entrada.pop(clave, None)
    elif valor == HEREDAR:
        entrada.pop(clave, None)
    else:
        entrada[clave] = valor
    return f"{etiqueta}: {valor}"


# ───────────────────────── lectura git sin tocar el árbol ─────────────────────────

def _git(raiz: Path, *args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["git", "--no-optional-locks", "-C", str(raiz), *args],
                              capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None


def rama_principal(raiz: Path, configurada: str = "") -> str | None:
    """Rama principal del repositorio: solo `configurada` si se indicó, o la primera existente de main/master."""
    candidatas = (configurada,) if configurada else RAMAS_PRINCIPALES
    for rama in candidatas:
        r = _git(raiz, "rev-parse", "--verify", "--quiet", f"refs/heads/{rama}")
        if r is not None and r.returncode == 0:
            return rama
    return None


def _leer_blob(raiz: Path, ref: str, ruta: str) -> tuple[bytes | None, str]:
    """Lee `<ref>:<ruta>` como bytes sin tocar el árbol. Devuelve (None, '') si no existe; (None, error) si falla."""
    tipo = _git(raiz, "cat-file", "-t", f"{ref}:{ruta}")
    if tipo is None:
        return None, "git is not available"
    if tipo.returncode != 0:
        return None, ""
    if tipo.stdout.strip() != b"blob":
        return None, f"'{ruta}' in '{ref}' is not a regular file"
    datos = _git(raiz, "show", f"{ref}:{ruta}")
    if datos is None:
        return None, "git is not available"
    if datos.returncode != 0:
        return None, f"could not read '{ruta}' in '{ref}'"
    return datos.stdout, ""


# ───────────────────────── parseo y comparación de línea base ─────────────────────────

def _parsear(texto: str) -> dict[str, int] | None:
    """Parsea líneas `ruta<TAB>entero` ignorando líneas vacías y comentarios `#`. None si alguna fila no cumple."""
    filas: dict[str, int] = {}
    for linea in texto.splitlines():
        if not linea.strip() or linea.lstrip().startswith("#"):
            continue
        partes = linea.split("\t")
        if len(partes) != 2 or not partes[0].strip() or not _ENTERO_NO_NEG.fullmatch(partes[1]):
            return None
        filas[partes[0]] = int(partes[1])
    return filas


def _contar_diff_lineas(antes: str, despues: str) -> tuple[int, int]:
    sm = difflib.SequenceMatcher(None, antes.splitlines(), despues.splitlines())
    agregadas = sum(j2 - j1 for tag, _, _, j1, j2 in sm.get_opcodes() if tag in ("insert", "replace"))
    borradas = sum(i2 - i1 for tag, i1, i2, _, _ in sm.get_opcodes() if tag in ("delete", "replace"))
    return agregadas, borradas


def _formatear_diferencia(base_bytes: bytes | None, tarea_bytes: bytes | None) -> str:
    if tarea_bytes is None:
        return "Baseline: missing"
    if base_bytes is None:
        try:
            texto_tarea = tarea_bytes.decode("utf-8")
            filas = _parsear(texto_tarea)
        except UnicodeDecodeError:
            filas = None
            texto_tarea = tarea_bytes.decode("utf-8", errors="replace")
        if filas is not None:
            return f"Baseline: new file ({len(filas)} rows)"
        return f"Baseline: changed, unparseable (+{len(texto_tarea.splitlines())}/-0 lines)"
    if base_bytes == tarea_bytes:
        return "Baseline: unchanged"
    try:
        texto_base = base_bytes.decode("utf-8")
        texto_tarea = tarea_bytes.decode("utf-8")
        base_filas = _parsear(texto_base)
        tarea_filas = _parsear(texto_tarea)
    except UnicodeDecodeError:
        base_filas = tarea_filas = None
        texto_base = base_bytes.decode("utf-8", errors="replace")
        texto_tarea = tarea_bytes.decode("utf-8", errors="replace")
    if base_filas is None or tarea_filas is None:
        a, b = _contar_diff_lineas(texto_base, texto_tarea)
        return f"Baseline: changed, unparseable (+{a}/-{b} lines)"
    agregadas = sorted((r, v) for r, v in tarea_filas.items() if r not in base_filas)
    subidas = sorted((r, base_filas[r], tarea_filas[r])
                     for r in base_filas if r in tarea_filas and tarea_filas[r] > base_filas[r])
    bajadas = sum(1 for r, v in base_filas.items() if r not in tarea_filas or tarea_filas[r] < v)
    if not agregadas and not subidas and not bajadas:
        return "Baseline: unchanged"
    if not agregadas and not subidas:
        return f"Baseline: lowered only ({bajadas})"
    partes: list[str] = []
    if agregadas:
        partes.append(f"{len(agregadas)} row(s) added ({'; '.join(f'{r} {v}' for r, v in agregadas)})")
    if subidas:
        partes.append(f"{len(subidas)} value(s) raised ({'; '.join(f'{r} {a}→{b}' for r, a, b in subidas)})")
    if bajadas:
        partes.append(f"{bajadas} lowered/removed")
    return "Baseline: " + "; ".join(partes)


def comparar_baseline(proyecto: str, repo: str, commit: str, branch: str) -> tuple[str, str]:
    """Compara `size_baseline` entre la rama principal y el commit (o rama) de la tarea.
    Devuelve (linea_baseline, aviso). Sin `size_baseline` configurado devuelve ('', '')."""
    entrada = _proyectos().get(proyecto, {})
    ruta_base = opcion_repo(entrada, CLAVE_BASE, repo)
    if not ruta_base:
        return "", ""
    try:
        raiz = _raiz(proyecto, verificar_existe=False)
    except ErrorMemoria as e:
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): {e}"
    if repo:
        raiz = raiz / repo
    raiz = raiz.resolve()
    if not raiz.is_dir() or not _es_repo(raiz):
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): {raiz} is not a git repository."
    comprobacion = _git(raiz, "rev-parse", "--git-dir")
    if comprobacion is None:
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): git is not available."
    if comprobacion.returncode != 0:
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): git failed in {raiz}."
    cfg_rama = opcion_repo(entrada, CLAVE_RAMA, repo)
    rama_base = rama_principal(raiz, cfg_rama)
    if not rama_base:
        esperada = f"'{cfg_rama}'" if cfg_rama else "'main' or 'master'"
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): main branch {esperada} not found."
    ref_tarea = (commit or "").strip() or (branch or "").strip()
    if not ref_tarea:
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): no task commit or branch available."
    existe_ref = _git(raiz, "rev-parse", "--verify", "--quiet", f"{ref_tarea}^{{commit}}")
    if existe_ref is None:
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): git is not available."
    if existe_ref.returncode != 0:
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): commit or branch '{ref_tarea}' not found."
    base_bytes, err_base = _leer_blob(raiz, rama_base, ruta_base)
    if err_base:
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): {err_base}."
    tarea_bytes, err_tarea = _leer_blob(raiz, ref_tarea, ruta_base)
    if err_tarea:
        return "", f"⚠ Could not compare `size_baseline` ({ruta_base}): {err_tarea}."
    return _formatear_diferencia(base_bytes, tarea_bytes), ""
