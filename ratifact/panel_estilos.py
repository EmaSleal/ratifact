"""Inline stylesheet of the `ratifact web` pages (the only CSS; no external resources)."""
from __future__ import annotations

ESTILO = """
body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 64rem; padding: 0 1rem; color: #1c1c1c; }
h1 { font-size: 1.5rem; margin-bottom: .25rem; }
h2 { font-size: 1.1rem; margin-top: 2rem; border-bottom: 1px solid #ddd; padding-bottom: .25rem; }
p.sub { color: #555; margin-top: 0; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: .3rem .5rem; border-bottom: 1px solid #eee; vertical-align: top; }
th { color: #555; font-weight: 600; }
td.id, td.fecha { white-space: nowrap; font-variant-numeric: tabular-nums; }
.vacio { color: #555; font-style: italic; }
.avisos { background: #fff4e5; border: 1px solid #f0c27b; padding: .5rem 1rem; }
p.nav { margin-bottom: 1rem; }
a { color: #0b57a4; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; background: #f7f7f7; border: 1px solid #e5e5e5;
      padding: .75rem; font-size: .9rem; }
form.buscar { display: flex; gap: .5rem; margin: 1rem 0; }
form.buscar input { flex: 1; padding: .4rem .6rem; font-size: 1rem; }
form.buscar button { padding: .4rem .9rem; font-size: 1rem; }
"""
