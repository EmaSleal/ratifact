"""Inline stylesheet of the `ratifact web` pages (the only CSS; no external resources). Every colour is a variable
defined once per theme; the dark theme follows the device. Each colour has one use: red = overdue or not read,
orange = awaiting review, pink = background of the selected item. Sizes are relative so the browser's zoom and font
size are respected: base 17 px, nothing smaller than 15 px."""
from __future__ import annotations

ESTILO = """
:root { --fondo: #F6F0E4; --barra: #E7E5E1; --tarjeta: #FFFCF6; --letra: #141210; --sec: #4F4A44;
        --rojo: #A8201A; --naranja: #9A4300; --rosa: #F8D9DA; --linea: #CFC9BE; color-scheme: light dark; }
@media (prefers-color-scheme: dark) {
  :root { --fondo: #1A1714; --barra: #26241F; --tarjeta: #221F1B; --letra: #F6F0E4; --sec: #C9C2B6;
          --rojo: #FF9088; --naranja: #FFB066; --rosa: #54292D; --linea: #4A453D; }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--fondo); color: var(--letra); font-family: system-ui, sans-serif;
       font-size: 1.0625rem; line-height: 1.5; overflow-wrap: anywhere; }
body > h1, body > p { margin: 1rem 1.5rem; }
.marco { display: grid; grid-template-columns: 17rem minmax(0, 1fr); min-height: 100vh; }
.marco.solo { grid-template-columns: minmax(0, 1fr); }
main { min-width: 0; padding: .5rem 1.5rem 2rem; max-width: 84rem; }
nav.barra { background: var(--barra); border-right: 1px solid var(--linea); padding: 1rem .75rem; min-width: 0; }
nav.barra ul { list-style: none; margin: 0; padding: 0; }
nav.barra li { display: flex; align-items: baseline; justify-content: space-between; gap: .5rem; }
nav.barra a { flex: 1 1 auto; min-width: 0; padding: .3rem .5rem; border-radius: .3rem; text-decoration: none; }
nav.barra a:hover { text-decoration: underline; }
nav.barra a[aria-current], .periodos a[aria-current] { background: var(--rosa); font-weight: 600; }
.cuenta { flex: none; color: var(--sec); font-size: .9375rem; padding: .3rem .5rem; }
.noleido { flex: none; color: var(--rojo); font-size: .9375rem; padding: .3rem .5rem; }
.oculto { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
h1 { font-size: 1.75rem; line-height: 1.25; margin: 1rem 0 .25rem; }
h2 { font-size: 1.25rem; margin: 0 0 .5rem; border-bottom: 1px solid var(--linea); padding-bottom: .25rem; }
main > h2, main > table, main > ul, main > .avisos { margin-top: 1.5rem; }
p.sub { color: var(--sec); margin-top: 0; }
.vacio { color: var(--sec); font-style: italic; }
a { color: var(--letra); text-underline-offset: .15em; }
a:focus-visible, input:focus-visible, button:focus-visible { outline: 3px solid var(--letra); outline-offset: 2px; }
table { border-collapse: collapse; width: 100%; font-size: 1rem; }
th, td { text-align: left; padding: .4rem .5rem; border-bottom: 1px solid var(--linea); vertical-align: top;
         min-width: 10ch; }
th { color: var(--sec); font-weight: 600; font-size: .9375rem; }
td.id, td.fecha { white-space: nowrap; font-variant-numeric: tabular-nums; }
p.avisos, div.avisos { background: var(--tarjeta); border: 1px solid var(--sec); padding: .5rem 1rem; }
div.avisos h2 { color: var(--rojo); }
p.nav { margin: 1rem 0; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; background: var(--tarjeta); border: 1px solid var(--linea);
      padding: .75rem; font-size: .9375rem; }
form.buscar { display: flex; gap: .5rem; margin: 1rem 0; }
form.buscar input { flex: 1; min-width: 0; }
input, button { font: inherit; color: var(--letra); background: var(--tarjeta); border: 1px solid var(--sec);
                border-radius: .3rem; padding: .4rem .7rem; }
button { background: var(--barra); cursor: pointer; }
.totales { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 1rem; margin: 1rem 0; }
.total { background: var(--tarjeta); border: 1px solid var(--linea); border-radius: .5rem; padding: .6rem 1rem;
         color: var(--sec); font-size: .9375rem; }
.total strong { display: block; font-size: 2rem; line-height: 1.1; color: var(--letra); }
.total.rojo strong { color: var(--rojo); }
.total.naranja strong { color: var(--naranja); }
.rejilla { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; align-items: start; }
.tarjeta { background: var(--tarjeta); border: 1px solid var(--linea); border-radius: .5rem; padding: .75rem 1rem;
           min-width: 0; }
.tarjeta.ancha { grid-column: 1 / -1; }
.vencido { color: var(--rojo); font-weight: 600; }
.tarjeta table, .tarjeta tbody { display: block; }
.tarjeta tr { display: flex; flex-wrap: wrap; gap: 0 .9rem; padding: .45rem 0; border-bottom: 1px solid var(--linea); }
.tarjeta tr:first-child { display: block; position: relative; height: 0; padding: 0; border: 0; overflow: hidden; }
.tarjeta th { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap;
              padding: 0; border: 0; min-width: 0; }
.tarjeta td { display: block; padding: 0; border: 0; min-width: 0; color: var(--sec); font-size: .9375rem; }
.tarjeta td:nth-child(3) { order: -1; flex: 1 0 100%; color: var(--letra); font-size: 1.0625rem; }
.tarjeta td:empty { display: none; }
.periodos { display: flex; flex-wrap: wrap; align-items: baseline; gap: .4rem; margin: 1rem 0; }
.periodos a { padding: .25rem .6rem; border-radius: .3rem; border: 1px solid var(--linea); text-decoration: none; }
.periodos a:hover { text-decoration: underline; }
.periodos a[aria-current] { border-color: var(--sec); }
.flujo-resumen { background: var(--tarjeta); border: 1px solid var(--linea); border-radius: .5rem;
                 padding: .35rem .75rem; margin: .75rem 0 1.25rem; }
.flujo-resumen table { font-size: .9375rem; line-height: 1.3; }
.flujo-resumen th, .flujo-resumen td { padding: .26rem .5rem; min-width: 0; }
.flujo-resumen tr:last-child td { border-bottom: 0; }
.flujo-resumen .noleido { padding: 0; }
.flujo-num { white-space: nowrap; font-variant-numeric: tabular-nums; }
.flujo-proyecto { background: var(--tarjeta); border: 1px solid var(--linea); border-radius: .5rem;
                  padding: .85rem 1rem; margin: 1rem 0; min-width: 0; }
.flujo-proyecto h2 { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline;
                     gap: .25rem .75rem; }
.flujo-meta { color: var(--sec); font-size: .9375rem; margin: .4rem 0; }
.flujo-datos { display: flex; flex-wrap: wrap; gap: .35rem 1.25rem; margin: .6rem 0 0; font-size: .9375rem; }
.flujo-datos p { margin: 0; }
.flujo-nota { color: var(--sec); font-size: .9375rem; margin: 1.25rem 0 0; }
.flujo-marca { font-weight: 600; color: var(--letra); }
.flujo-etq { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
@media (max-width: 899px) {
  .marco { grid-template-columns: minmax(0, 1fr); }
  nav.barra { border-right: 0; border-bottom: 1px solid var(--linea); }
  nav.barra ul { display: flex; flex-wrap: wrap; gap: .25rem .5rem; }
  main { padding: .5rem 1rem 2rem; }
  .totales, .rejilla { grid-template-columns: minmax(0, 1fr); }
  main table, main tbody, main tr, main td { display: block; }
  main tr { padding: .45rem 0; border-bottom: 1px solid var(--linea); }
  main td { padding: .1rem 0; border: 0; }
  main td { min-width: 0; }
  main tr:first-child { position: relative; height: 0; padding: 0; border: 0; overflow: hidden; }
  main th { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap;
            padding: 0; border: 0; min-width: 0; }
  .flujo-etq { position: static; width: auto; height: auto; overflow: visible; clip-path: none; white-space: normal;
               color: var(--sec); }
  .flujo-resumen td { padding: .1rem 0; white-space: normal; }
  .flujo-resumen th { padding: 0; }
  .flujo-resumen td:first-child { font-weight: 600; }
}
"""
