# Un `import type` no pisa al import de valores del mismo módulo (#107, v1.5.1)

## Estado

- **Registrado el 2026-11-28, antes de cambiar slurp y antes de medir.** El criterio del banco
  (sección 4) lo fijó el autor en estos términos; este documento entra en un commit propio,
  antes del arreglo.
- **Ampliado por el autor tras la revisión a mano** (sección 6): nombres declarados dos veces e
  import por defecto, en commits propios.
- **Resultado** (`import-type-v1.5.1/resultados/medicion.md` y `revision-manual.md`):
  - aristas: +98 y −181 en los 14 proyectos;
  - revisión a mano: 20 de 20 añadidas correctas; de las quitadas, 14 de 20 eran falsas y 6
    correctas (el coste del silencio);
  - banco: el recall no cambia en ninguna pregunta, así que **cumple el criterio**; los juegos
    etiquetados tampoco cambian.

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
- **Arreglado en la v1.5.1 por decisión del autor (sección 6).** La regla del default solo se
  aplica si el nodo import registra un import por defecto (`_ts_default_symbol`). El default que va
  detrás de un import con nombre del mismo módulo pasa de una arista falsa a silencio.

## 6. Ampliación del autor tras la revisión a mano: nombres declarados dos veces

La revisión a mano de las aristas nuevas de #107 encontró un falso positivo (H05).

- **El caso.** `src/jsx/dom/index.test.tsx` de hono declara `const Child` diez veces, cada una en
  su callback de test. tree-sitter las junta en un solo nodo, el de la L792, y le atribuía las
  llamadas de todas las copias: `Child → useEffect` es del `Child` de la L2800.
- **No lo introduce #107, ya existía.** En hono v1.5.0, 59 de 961 aristas `calls`/`renders` salían
  de un id declarado varias veces en su fichero. #107 destapaba 7 más, todas falsas para su propia
  declaración.
- **Decisión del autor (opción 3): antes del banco, en commits separados y con tests primero.**
  1. **La regla de la rama regex (v1.5) también en tree-sitter**, pero solo para duplicados de
     verdad: el mismo nombre en el mismo ámbito, es decir, el mismo id.
     - Un id así ni es destino de llamadas ni se queda con las de sus cuerpos, que pasan a la
       definición que lo contiene; lo mismo vale para todo lo declarado dentro de él
       (`_ts_ambiguous_ids`, común a las dos ramas).
     - No son duplicados:
       - las firmas de sobrecarga, que no tienen cuerpo;
       - un getter y su setter (`get x`/`set x`), que son un accesor cada uno;
       - métodos con el mismo nombre en clases distintas, que tienen otro id.
     - En la rama regex, una declaración cuenta una vez por cuerpo distinto. En código sin punto
       y coma, una firma de sobrecarga toma el cuerpo de su implementación, y es el mismo cuerpo.
     - **La rama regex ya quitaba aristas en tres de esos casos:** sobrecargas de función,
       sobrecargas de método y el par get/set. Contaba cada nodo como declaración. Se arregla
       igual.
     - Python no cambia. Tests en Python: `@overload`, `@property` con `@x.setter`, definiciones
       en `if TYPE_CHECKING: … else: …` y el mismo método en dos clases conservan sus aristas.
  2. **El default solo se resuelve a través de un import por defecto** (sección 5).
  3. Medición con los tres arreglos juntos:
     - aristas añadidas y quitadas en los 14 proyectos, por relación y por motivo;
     - 20 añadidas revisadas a mano (un falso positivo detiene el trabajo);
     - 20 quitadas revisadas a mano, para comprobar que eran falsas;
     - el banco, con el criterio de la sección 4.
