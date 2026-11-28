# Un `import type` no pisa al import de valores del mismo módulo (#107, v1.5.1)

## Estado

- **Registrado el 2026-11-28, antes de cambiar slurp y antes de medir.** El criterio del banco
  (sección 4) lo fijó el autor en estos términos; este documento entra en un commit propio,
  antes del arreglo.

## El problema

```ts
import type { DialogProps } from "./m";   // primero el de tipos...
import { Dialog, helper } from "./m";     // ...y el de valores se pierde
```

- **Causa.** Los dos imports dan el mismo id de nodo import (`<ámbito>.import_m`), y
  `_assemble_graph` deduplica los nodos quedándose con el primero. El de tipos no lleva símbolos
  (`_imported_symbols`) ni módulo resuelto (`_source_module`), así que el resolutor entre
  ficheros de TypeScript no tiene adónde llevar las aristas pendientes.
- **Efecto.** Ninguna `calls` ni `renders` hacia `./m` desde ese fichero, en las dos ramas
  (tree-sitter y regex). Ya pasaba en la v1.4 con las `calls`.
- **Alcance en el HEAD del banco** (cuenta aproximada por regex, `docs/design/jsx-v1.5/resultados/banco-real.md`):
  - hono: 47 de 424 ficheros;
  - PrismaStats: 1 de 181;
  - excalidraw, prometheus y ky: 0.

## 1. El cambio

**Un import que solo trae tipos se comporta como hoy; lo único que cambia es que no pisa al de
valores.**

- Si dos registros de import comparten id y el que se guardó no lleva símbolos pero el nuevo sí,
  gana el nuevo, en el sitio del primero.
- En cualquier otro caso, el primero sigue ganando como hoy:
  - dos imports de valores del mismo módulo;
  - un import de tipos después del de valores.
- Se hace en la deduplicación de `_assemble_graph`, que es común a las dos ramas y a
  `--smart`. Ninguna rama cambia lo que emite.
- Un import de tipos solo sigue dando:
  - su nodo import, sin símbolos;
  - su arista `imports_from`;
  - ninguna arista hacia el módulo.

## 2. Tests (en las dos ramas)

1. `import type` antes y después del import de valores.
2. `import { type X, Y }`, con el modificador dentro de las llaves.
3. `import type X from "./m"`, por defecto: solo, y junto a un import de valores.
4. `export type { X } from "./m"` y `export { Y } from "./m"` del mismo módulo. Hoy un
   `export … from` no crea nodo import en ninguna rama, y debe seguir así.
5. Dos imports de valores del mismo módulo.
6. Un import que solo trae tipos, solo: el mismo nodo y las mismas aristas que hoy.

## 3. Medición

- Aristas nuevas en hono y PrismaStats (HEAD del banco), por relación.
- **Revisión a mano de 20 aristas nuevas** elegidas al azar, contra el código. **Un solo falso
  positivo detiene el trabajo** y se informa al autor.
- El banco de 1.525 preguntas con y sin el arreglo, y los dos juegos etiquetados. Detalles:
  - un solo proceso;
  - se comprueba `memory_pressure` antes de cada proyecto y se espera si no está en estado
    normal;
  - datos en `~/slurp-bench/v151/`.
- Tabla por proyecto.

## 4. Criterio del banco (del autor, fijado antes de medir)

- El **recall medio a 4000 en markdown de los 6 proyectos de validación** no puede bajar más de
  **0,01** frente a la v1.5.0.
- **Ningún proyecto** puede bajar más de **0,03**.
  - Se lee como en la v1.5: cualquiera de los 14, derivación incluida.
- Los juegos etiquetados (PrismaStats 15, slurp 16) se informan aparte.

## 5. Hallazgo previo, fuera de este cambio

Al preparar los tests de «dos imports de valores» salió un **falso positivo anterior**, con la
misma raíz (un nodo import por módulo y ámbito):

```ts
import { other } from "./m";
import Dialog2 from "./m";
Dialog2();          // sale `calls → other`
```

- **Causa.** El default se resuelve con la regla «el único símbolo del nodo import». El nodo que
  sobrevive es el del import con nombre, con un único símbolo (`other`).
- Pasa en las dos ramas y ya pasaba en la v1.4.0.
- **En el HEAD del banco no aparece:** ningún fichero de PrismaStats, hono, excalidraw,
  prometheus o ky tiene un default que no sea el primer import de valores de su módulo.
- El arreglo de #107 podría destaparlo en un fichero que hoy no da aristas:
  `import type` + `import { a }` + `import D` del mismo módulo. La medición comprueba que
  ninguna arista nueva sea un default resuelto a través de un import con nombre.
- Queda documentado con un test `xfail(strict=True)` y pendiente de decisión del autor. Un
  arreglo posible, de una línea: aplicar la regla del default solo si el nodo import registra
  un import por defecto. No entra en #107.
