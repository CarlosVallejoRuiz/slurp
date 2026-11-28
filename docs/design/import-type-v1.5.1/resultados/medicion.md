# v1.5.1: medición de los tres arreglos juntos (2026-11-28)

Los tres arreglos, cada uno sobre el anterior:

- `a06976b`: un `import type` ya no pisa al import de valores (#107);
- `1b61ca1`: un nombre declarado dos veces en un ámbito es silencio en las dos ramas;
- `695df3b`: el default solo se resuelve a través de un import por defecto.

Diseño, criterio y decisiones del autor: `../../import-type-v1.5.1.md`. Datos en `~/slurp-bench/v151/`.

## 1. Aristas añadidas y quitadas en los 14 proyectos (`new_edges.py`)

Cada HEAD del banco se indexa con los cuatro snapshots (v1.5.0 y cada arreglo encima del
anterior). El motivo de cada arista es el paso en el que entra o sale para quedarse.

| Proyecto | Aristas v1.5.0 → v1.5.1 | Añadidas | Quitadas |
|---|---|---|---|
| hono | 3.415 → 3.430 | 86 | 71 |
| caddy | 11.013 → 10.915 | 0 | 98 |
| excalidraw | 12.015 → 12.015 | 9 | 9 |
| ky | 873 → 872 | 2 | 3 |
| PrismaStats | 2.284 → 2.285 | 1 | 0 |
| Los otros 9 (sqlalchemy, prometheus, commons-lang, tokio, jsoup, ripgrep, gin, click, slurp) | sin cambios | 0 | 0 |
| **Total** | | **98** | **181** |

| Motivo | Relación | Añadidas | Quitadas |
|---|---|---|---|
| #107: el import de valores ya no queda oculto | `calls` | 90 | |
| Nombre declarado dos veces: la llamada pasa a la definición que la contiene | `calls` / `renders` | 7 / 1 | |
| Nombre declarado dos veces: llamador ambiguo | `calls` / `renders` | | 97 / 41 |
| Nombre declarado dos veces: destino ambiguo | `calls` / `renders` | | 41 / 2 |
| Default solo a través de un import por defecto | — | 0 | 0 |

- **Ningún id de nodo cambia** en ningún proyecto. Con #107 solo cambia la línea de los nodos
  import afectados (56 en hono, 3 en PrismaStats), que ahora apuntan al import de valores.
- **#107 añade 97 aristas por sí solo.** 7 de ellas salen de nombres declarados varias veces en
  `src/jsx/dom/index.test.tsx` de hono (el falso positivo H05 de la primera revisión), y el
  arreglo de duplicados las quita.
- **Las 98 de caddy salen de un único fichero:** `modules/caddyhttp/encode/testdata/caddy_asciinema_player.js`,
  un bundle minificado de una sola línea que caddy guarda como datos de test. No se salta porque
  no se llama `*.min.js`. El minificado reutiliza nombres cortos en decenas de ámbitos.
- **Ids ambiguos** (declarados dos veces en un ámbito):
  - hono: 103;
  - ky: 32;
  - caddy: 29;
  - excalidraw: 16;
  - prometheus: 1 (sin aristas que mover);
  - el resto: 0.
- **El default no mueve nada en los HEAD.** Ya se había comprobado que ningún fichero del banco
  tiene un default detrás de un import con nombre del mismo módulo.
- **La rama regex no recupera ninguna sobrecarga ni par get/set en los HEAD.** Solo indexa por
  regex los ficheros cuyo árbol se rompe, y ninguno de ellos los tiene.

## 2. Revisión a mano (`handcheck.py`, detalle en `revision-manual.md`)

- **Añadidas: 20 de 20 correctas.** No hay falso positivo; el trabajo sigue.
- **Quitadas: 14 de 20 eran falsas; 6 eran correctas.** Las 6 son el coste del silencio, que
  también quita las aristas de la primera copia, la que representa el nodo:
  - 5 del bundle minificado de caddy: funciones del runtime de SolidJS cuyo nombre corto se repite
    en otro ámbito, una de ellas recursiva, y un método de objeto literal;
  - 1 de un helper de test de hono declarado 6 veces.
- **Hueco anterior que la regla no ve** (`phantoms.py`): declaraciones dentro del valor de un
  `const` que no es una función, que `_TSVisitor` no emite y el pase de llamadas sí recorre. Hay
  **15 aristas, todas en el mismo bundle de caddy**, y 0 en el resto. No se arregla en la v1.5.1.

## 3. El banco de 1.525 preguntas (`bank_real.py`, `analyze.py`)

- **Con los arreglos:** cada grafo padre reindexado con `695df3b`; un solo proceso; antes de cada
  proyecto se comprueba que la presión de memoria del kernel sea normal.
- **Sin los arreglos:** la corrida de la v1.5 (`~/slurp-bench/v15/bank-real/`, sobre `c210b1d`),
  cuyo `slurp/` es el de la v1.5.0 salvo la cadena de versión de `__init__.py`, que
  `index_project` no lee.
  - `spot_check.py` indexa con el snapshot de la v1.5.0 el padre de la primera pregunta de cada
    proyecto con TypeScript (PrismaStats, hono, excalidraw, prometheus y ky): los nodos y las
    `renders` son los mismos que escribió aquella corrida en los cinco.

**Criterio (fijado antes de medir): se cumple.** El recall no cambia en ninguna pregunta.

| | v1.5.0 | v1.5.1 | Δ |
|---|---|---|---|
| **Validación, media de 6** | 0,6774 | 0,6774 | **0** |
| Peor proyecto de los 14 | | | **0** |
| Derivación, media de 7 | 0,7371 | 0,7371 | 0 |

| Proyecto | Grupo | v1.5.0 | v1.5.1 | mejor / peor | grafos con otros nodos o `renders` | `renders` (mediana) |
|---|---|---|---|---|---|---|
| ky (120) | derivación | 0,959 | 0,959 | 0 / 0 | 0 | 0 |
| PrismaStats (68) | derivación | 0,610 | 0,610 | 0 / 0 | 0 | 258 → 258 |
| hono (120) | derivación | 0,893 | 0,893 | 0 / 0 | 120 | **41 → 10** |
| jsoup (120) | derivación | 0,646 | 0,646 | 0 / 0 | 0 | 0 |
| caddy (120) | derivación | 0,714 | 0,714 | 0 / 0 | 0 | 0 |
| tokio (120) | derivación | 0,800 | 0,800 | 0 / 0 | 0 | 0 |
| sqlalchemy (120) | derivación | 0,538 | 0,538 | 0 / 0 | 0 | 0 |
| gin (120) | validación | 0,824 | 0,824 | 0 / 0 | 0 | 0 |
| click (120) | validación | 0,775 | 0,775 | 0 / 0 | 0 | 0 |
| ripgrep (99) | validación | 0,587 | 0,587 | 0 / 0 | 0 | 0 |
| excalidraw (120) | validación | 0,599 | 0,599 | 0 / 0 | 120 | 383,5 → 384,5 |
| commons-lang (120) | validación | 0,740 | 0,740 | 0 / 0 | 0 | 0 |
| prometheus (120) | validación | 0,539 | 0,539 | 0 / 0 | 0 | 142 → 142 |
| slurp (38) | — | 0,834 | 0,834 | 0 / 0 | 0 | 0 |

- La columna de grafos solo compara el número de nodos y de `renders`. Las `calls` cambian
  también en PrismaStats, caddy y ky sin que se vea ahí.
- **hono:** casi todas sus `renders` eran de componentes de test declarados varias veces en un
  fichero (`App`, `Child`, `Counter`…), y ahora son silencio.
- **Ningún nodo relevante se pierde** en ninguna de las 1.525 preguntas.

| Juegos etiquetados (4000, markdown) | v1.5.0 | v1.5.1 |
|---|---|---|
| PrismaStats (15) | 0,933 | 0,933, ninguna peor |
| slurp (16) | 0,938 | 0,938, ninguna peor |

- Los cambios caen sobre todo en ficheros de test, que no compiten por el presupuesto, en un bundle
  de datos de test y en aristas que no llegan a mover el orden de ninguna pregunta.
