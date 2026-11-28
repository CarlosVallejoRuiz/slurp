# v1.5.1: revisión a mano de las aristas añadidas y quitadas (2026-11-28)

**Qué se revisó.**

- Los tres arreglos juntos (`695df3b`) frente a la v1.5.0, en el HEAD de los 14 proyectos del
  banco (`new_edges.py`): 98 aristas añadidas y 181 quitadas.
- **20 añadidas y 20 quitadas**, sacadas con `random.Random(151)` (`handcheck.py`; evidencia en
  `~/slurp-bench/v151/handcheck/sample.txt`).
- La evidencia de cada arista:
  - las declaraciones del llamador y del destino, tal como las emite el propio `_TSVisitor`, con
    su tramo en bytes (un bundle minificado es una sola línea); la del nodo es la primera;
  - los imports del módulo destino (también los de tipos);
  - cada uso del nombre, con las funciones que lo envuelven, sacadas de tree-sitter
    directamente;
  - una pista mecánica que después se comprueba a mano:
    - si la primera copia del llamador usa el destino en su propio cuerpo;
    - a qué copia del destino se liga cada uso según el ámbito de JavaScript.
- Una arista es **correcta** si el nodo del llamador (su primera declaración) hace la llamada o el
  render, y el nombre se liga al nodo del destino.
- Antes, sobre #107 solo, se revisaron otras 20 (`sample-107-solo.txt`). De ahí salió el falso
  positivo H05, que llevó a la sección 6 del diseño.

## Añadidas: 20 de 20 correctas

Las 20 son de #107: un `import type` del mismo módulo iba delante del import de valores.

| | Arista | Dónde está el uso |
|---|---|---|
| A01 | `cookie.test → serializeSigned` | callbacks de test (nivel de módulo), L215 y L327 |
| A02 | `base.test.Partial → jsx` | cuerpo de `Partial`, L59 |
| A03 | `jwt.test → signing` | callbacks de test, L166 |
| A04 | `LinearRouter.match → UnsupportedPathError` | `throw new …`, L145 |
| A05 | `jwt.test.makeToken → signing` | cuerpo de `makeToken`, L177 |
| A06 | `aws-lambda/handler.test → getProcessor` | callbacks de test, L139… |
| A07 | `accepts.test → defaultMatch` | callbacks de test, L36 |
| A08 | `cloudflare-pages/handler.test → serveStatic` | callbacks de test, L260 |
| A09 | `createCssContext → cssCommon` | `const css = …` dentro de `createCssContext`, que no es nodo: la llamada es del que la contiene |
| A10 | `buildMatcher → convertIPv6ToBinary` | `registerStaticRule`, un `const` anidado que no es nodo, L71 |
| A11 | `bun/websocket.test → createBunWebSocket` | callbacks de test, L226 |
| A12 | `jsx/dom/index.test → build` | callbacks de test, L149 |
| A13 | `jsx/dom/index.test → useRef` | callbacks de test, L582 |
| A14 | `aws-lambda/src/handler.test → defaultIsContentTypeBinary` | callbacks de test, L117 |
| A15 | `useFormStatus → useContext` | cuerpo, L46 |
| A16 | `bun/conninfo.test → getConnInfo` | callbacks de test, L33 |
| A17 | `jsx/base.test → jsx` | callbacks de test, L66 |
| A18 | `validator.test → validator` | callbacks de test, L71 |
| A19 | `Node.insert → splitRoutingPath` | cuerpo, L31 |
| A20 | `benchmark.update → build` | cuerpo, L41 |

## Quitadas: 14 eran falsas y 6 correctas

| | Arista quitada | Veredicto | Por qué |
|---|---|---|---|
| R01 | hono `AsyncComponent → ChildAsyncComponent` | falsa | el render está en la copia 2 de `AsyncComponent` (L179); el nodo es la de la L68 |
| R02 | caddy `x → l` | **correcta** | bundle minificado (runtime de SolidJS): la primera `x` (`indexArray`) llama a la primera `l` (`untrack`) |
| R03 | hono `Parent → Child` | falsa | la primera `Parent` renderiza la copia 6 de `Child` (L2800), no la del nodo (L792) |
| R04 | caddy `S → J` | falsa | la llamada está en la otra `S` |
| R05 | caddy `S → c` | falsa | ídem |
| R06 | caddy `U → U` | **correcta** | la primera `U` (`cleanNode`) se llama a sí misma: una recursión |
| R07 | caddy `p → C` | falsa | la primera `p` no llama a `C` |
| R08 | caddy `X → c` | **correcta** | la primera `X` (`render`) llama a la primera `c` (`createRoot`) |
| R09 | caddy `X → AA` | **correcta** | `render` llama a `insert` (`AA`, declarada una vez) |
| R10 | caddy `v → z` | falsa | la primera `v` no llama a `z` |
| R11 | hono `anotherApp → getPath` | **correcta** | la primera de las 6 copias de `anotherApp` (L2650) llama a `getPath` (L2651) |
| R12 | caddy `J → p` | falsa | la llamada está en una segunda `J` que `_TSVisitor` no emite (ver abajo) |
| R13 | hono `ChildCounter → setCount` | falsa | llama al `setCount` local de `const [count, setCount] = useState(0)`, no al `let setCount` de la L961 |
| R14 | hono `Component → Counter` | falsa | el render está en otra de las 11 copias de `Component` |
| R15 | caddy `L → w` | falsa | la primera `L` no llama a `w` |
| R16 | caddy `m → q` | falsa | la llamada está en una segunda `m` que `_TSVisitor` no emite |
| R17 | caddy `Wg.pushText → Zg` | **correcta** | el primer `pushText` llama a `Zg`; hay otro `pushText` en otro objeto literal de la misma función |
| R18 | hono `ComponentA → setCount` | falsa | `setCount` local de `useState`, como R13 |
| R19 | hono `App → SubApp` | falsa | la primera de las 103 copias de `App` no renderiza `SubApp` |
| R20 | hono `SubApp → setCount` | falsa | `setCount` local de `useState`, como R13 |

- **Las 6 correctas tienen la misma causa: el silencio también quita las aristas de la primera
  copia**, que es la que representa el nodo.
  - 5 son del bundle minificado de caddy (`modules/caddyhttp/encode/testdata/caddy_asciinema_player.js`,
    datos de test), donde los nombres cortos se repiten en otros ámbitos. Una es una recursión
    (R06) y otra un método de objeto literal (R17).
  - 1 es un helper de test de hono declarado 6 veces en un fichero (R11).
- Ninguna de las correctas es de producción fuera de ese bundle de datos de test.

## Lo que la regla no ve: declaraciones que `_TSVisitor` no emite

R12 y R16 sacaron un hueco anterior. `_TSVisitor.visit_lexical_declaration` no entra en el valor de
un `const` si no es una función (o un `memo`/`forwardRef` de React). `_TSCallVisitor` sí entra.

- En `const Pg = new X(…, function () { function J() {…} })` no hay nodo para esa `J`, pero el
  pase de llamadas apila el id `<fichero>.J`.
- Si ese id es el de otra declaración (una `function J` emitida en el mismo ámbito), las llamadas
  de la copia invisible caen en ella.
- La regla de duplicados no lo ve porque cuenta los nodos de `_TSVisitor`.
- **Medido en los 14 HEAD** (`phantoms.py`): **15 aristas, todas en el mismo bundle minificado de
  caddy**, y 0 en el resto (excalidraw, hono, PrismaStats, prometheus, ky…).
- No se arregla en la v1.5.1. Arreglarlo es contar también esas declaraciones, o hacer que
  `_TSVisitor` entre en los valores; lo segundo añade nodos.
