"""Comprobación de rama base en `update_task(..., 'in_review')` (ADR-071): lee git sin escribir ni hacer fetch
para verificar si la tarea contiene la punta de la rama principal local y remota, y si la principal local está
atrasada respecto de `origin/<principal>`."""
from __future__ import annotations

from pathlib import Path

from ratifact import linea_base as _linea_base
from ratifact.config import ErrorMemoria, _es_repo, _proyectos, _raiz


def _faltan_commits(raiz: Path, ancestro: str, descendiente: str) -> tuple[int | None, str]:
    """Commits alcanzables desde `ancestro` que faltan en `descendiente`, usando solo `merge-base --is-ancestor`
    y `rev-list --count`. Devuelve `(cantidad, '')` o `(None, error)`."""
    r = _linea_base._git(raiz, "merge-base", "--is-ancestor", ancestro, descendiente)
    if r is None:
        return None, "git is not available"
    if r.returncode == 0:
        return 0, ""
    if r.returncode != 1:
        return None, f"git failed checking ancestry for '{ancestro}'"
    conteo = _linea_base._git(raiz, "rev-list", "--count", f"{descendiente}..{ancestro}")
    if conteo is None:
        return None, "git is not available"
    if conteo.returncode != 0:
        return None, f"git failed counting commits for '{ancestro}'"
    try:
        return int(conteo.stdout.decode("utf-8", errors="replace").strip()), ""
    except ValueError:
        return None, f"unexpected git commit count for '{ancestro}'"


def _formatear(rama_base: str, tiene_remoto: bool, faltan_local: int, faltan_remota: int,
               atraso_local: int) -> tuple[str, str]:
    """Formatea la línea `Branch base:` exacta y el aviso opcional cuando hay algo que corregir."""
    partes: list[str] = []
    if faltan_local:
        partes.append(f"missing {faltan_local} commit(s) of {rama_base}")
    if faltan_remota:
        partes.append(f"missing {faltan_remota} commit(s) of origin/{rama_base}")
    if not partes:
        sufijo = f" and origin/{rama_base}" if tiene_remoto else ""
        partes.append(f"up to date with {rama_base}{sufijo}")
    if atraso_local:
        partes.append(f"local {rama_base} is {atraso_local} commit(s) behind origin/{rama_base}")
    linea = "Branch base: " + "; ".join(partes)
    aviso = f"⚠ {linea}" if (faltan_local or faltan_remota or atraso_local) else ""
    return linea, aviso


def comprobar_rama_base(proyecto: str, repo: str, commit: str, branch: str) -> tuple[str, str]:
    """Comprueba con lecturas de git si el commit (o rama) de la tarea contiene la rama principal local y remota,
    y si la principal local está atrasada respecto de `origin/<principal>`. Devuelve `(linea, aviso)`."""
    entrada = _proyectos().get(proyecto, {})
    try:
        raiz = _raiz(proyecto, verificar_existe=False)
    except ErrorMemoria as e:
        return "", f"⚠ Could not check branch base: {e}"
    if repo:
        raiz = raiz / repo
    raiz = raiz.resolve()
    if not raiz.is_dir() or not _es_repo(raiz):
        return "", f"⚠ Could not check branch base: {raiz} is not a git repository."
    comprobacion = _linea_base._git(raiz, "rev-parse", "--git-dir")
    if comprobacion is None:
        return "", "⚠ Could not check branch base: git is not available."
    if comprobacion.returncode != 0:
        return "", f"⚠ Could not check branch base: git failed in {raiz}."
    cfg_rama = _linea_base.opcion_repo(entrada, _linea_base.CLAVE_RAMA, repo)
    rama_base = _linea_base.rama_principal(raiz, cfg_rama)
    if not rama_base:
        esperada = f"'{cfg_rama}'" if cfg_rama else "'main' or 'master'"
        return "", f"⚠ Could not check branch base: main branch {esperada} not found."
    ref_tarea = (commit or "").strip() or (branch or "").strip()
    if not ref_tarea:
        return "", "⚠ Could not check branch base: no task commit or branch available."
    existe_ref = _linea_base._git(raiz, "rev-parse", "--verify", "--quiet", f"{ref_tarea}^{{commit}}")
    if existe_ref is None:
        return "", "⚠ Could not check branch base: git is not available."
    if existe_ref.returncode != 0:
        return "", f"⚠ Could not check branch base: commit or branch '{ref_tarea}' not found."
    sha_tarea = existe_ref.stdout.decode("utf-8", errors="replace").strip()
    ref_local = f"refs/heads/{rama_base}"
    faltan_local, err = _faltan_commits(raiz, ref_local, sha_tarea)
    if err or faltan_local is None:
        return "", f"⚠ Could not check branch base: {err}."
    ref_remota = f"refs/remotes/origin/{rama_base}"
    remoto = _linea_base._git(raiz, "rev-parse", "--verify", "--quiet", f"{ref_remota}^{{commit}}")
    if remoto is None:
        return "", "⚠ Could not check branch base: git is not available."
    tiene_remoto = remoto.returncode == 0
    faltan_remota, atraso_local = 0, 0
    if tiene_remoto:
        faltan_remota, err = _faltan_commits(raiz, ref_remota, sha_tarea)
        if err or faltan_remota is None:
            return "", f"⚠ Could not check branch base: {err}."
        atraso_local, err = _faltan_commits(raiz, ref_remota, ref_local)
        if err or atraso_local is None:
            return "", f"⚠ Could not check branch base: {err}."
    return _formatear(rama_base, tiene_remoto, faltan_local, faltan_remota, atraso_local)
