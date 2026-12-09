# ATA Tools — Arquitectura

> La caja de herramientas digital de operaciones F&B para Explora Atacama.
> Nació como manual —**The ATA Handbook**, nombre que tuvo hasta 2026-11— y
> creció hasta ser un set de herramientas con datos diarios de PGO (§3.9).
> Single-page, vanilla, sincronizado en tiempo real vía Firebase.
> Sirve como referencia para extender el programa con menos fricción
> y como documento explicativo para terceros.

---

## 1. Resumen en una página

**Qué es.** Una herramienta interna del salón que vive en una sola URL
(`gastrocycles.company`). Trilingüe (ES/EN/PT). Cinco vistas operativas
sobre un mismo header común. Sin framework, sin build step, sin
servidor propio: HTML/CSS/JS plano servido por GitHub Pages, con
Firebase Realtime Database como capa de datos en vivo para todo lo
que es operacional (turnos, postres, pedidos, comandas).

**Para qué sirve hoy.**

- Consulta del menú rotativo D1-D4 con alérgenos y maridajes
- Fichas de vinos con guion de venta por categoría
- Manual de coctelería (con o sin alcohol)
- Manual de café + sistema mesero ↔ barista para pedidos al espresso
- Comandera de mesa (E-Check) PIN-gateada para registrar pedidos
- Panel operativo (roster del turno + clima de terraza para el montaje)
- Ventana viva de tips de vino, intercalada en el listado de platos
- Corcho digital de viajeros: dietas, alergias y restricciones por
  habitación, con filtros y contadores (módulo `viajeros`)
- Experto: los estándares de comedor (pauta de observación GEO) para
  estudiarlos y practicarlos, por servicio y para el equipo (§3.8)
- Guía de Recepción: procedimientos del turno, tablas de consulta y
  plantillas de correo, con buscador transversal y uso sin red (§3.6)
- Carta editable por el equipo: textos, matriz, maridaje, foto, día y orden
  de cada plato, más vinos, tragos y rótulos, sin tocar código (módulo `med`, §3.7)

**Lo que la hace diferente de una "página web informativa".**

- Datos operativos vivos: turnos sincronizados desde Firebase, comandas
  sincronizables entre meseros en distintos dispositivos.
- Arquitectura extensible: agregar una familia nueva de productos
  (jugos, empanadas, sodas) son dos líneas en una sola tabla.
- Patrones de UI optimista + cola de escritura coalescente: los taps
  se sienten instantáneos aunque la red sea lenta.
- Trilingüe con un solo diccionario y un sistema de hooks que evita
  que módulos nuevos rompan los existentes.

---

## 2. Stack

| Capa | Tecnología | Justificación |
|---|---|---|
| Renderizado | HTML + CSS + JS vanilla | Cero build step. Editar = desplegar. Cualquier persona puede leer el código. |
| Datos en vivo | Firebase Realtime Database (compat SDK 10.12) | WebSocket para tiempo real + REST para fetches puntuales. Reglas abiertas en prototipo, fáciles de lockear con auth para producción. |
| Hosting | Vercel (auto-deploy por branch) | `main` → `gastrocycles.vercel.app` (producción). `staging` → URL fija para QA desde iPhone. `feature/*` y `fix/*` → preview por commit. Ver sección 12. **Cada deployment copia el árbol entero del repo y todos suman contra los 10 GB del plan Hobby** — por eso existe `.vercelignore` (§12). |
| Tipografía | Cormorant Garamond (italic 500/700) + Courier Prime monospace | Cargadas vía Google Fonts. Family declarada en CSS desde el inicio; sólo recientemente se cargó la real. |
| Instalable | PWA: `manifest.webmanifest` + `sw.js` (service worker propio, ~50 líneas) | Se agrega al home screen y abre sin chrome del browser. Network-first: el cache es red de emergencia, no fuente de verdad. Ver §2.1. |
| Archivos pesados | Firebase Storage: `estudio/` (audios del menú), `recepcion/` (guía) y `viajeros_fotos/` (fotos de huéspedes, con purga) | Fuera del repo a propósito: cada deploy de Vercel copia el árbol entero (§12) y el repo es público. Detrás del gate por reglas de Storage. Plan Blaze, bucket en US-EAST1, válvulas `EST_STORAGE_ON` / `RC_STORAGE_ON` / `VJ_FOTO_ON`. Ver §3.4, §3.6 y §4.6. |
| Clima | Open-Meteo (REST, sin API key) | **Único tercero fuera de Firebase.** Gratis, CORS abierto y sin registro — en una app sin build step, una API key quedaría visible en el HTML. Si cae, el módulo se apaga solo. Ver §3.2. |
| Telemetría | Vercel Analytics (`/_vercel/insights/script.js`) | Pageviews ligeros, sin más. Da 404 en local — solo existe en el deploy de Vercel. |

**Por qué no hay framework.** El programa es lo bastante chico para que
el costo cognitivo de un framework supere su beneficio. Lo bastante
grande para que algunas convenciones internas hagan la diferencia.
La complejidad la maneja la disciplina de patrones, no la dependencia.

### 2.1 PWA — el handbook instalado en el home screen

**Está activa, no es potencial.** El garzón agrega el handbook a la
pantalla de inicio y se abre sin barra de URL ni pestañas, como una app.
Tres archivos en la raíz la sostienen, ninguno con build step:

| Archivo | Rol |
|---|---|
| `manifest.webmanifest` | Nombre, `display:standalone`, colores, y los íconos de Android/Chrome. |
| `sw.js` | Service worker. **Network-first**, cache solo como red de emergencia. |
| `index.html` `<head>` | Metas `apple-*` + `apple-touch-icon`. En iOS mandan estas, no el manifest. |

**Por qué network-first y no cache-first.** Es la decisión que define el
service worker y va contra el default de la mayoría de las PWA. Esto es
una herramienta de operación en vivo: mostrar un menú viejo a hora de
servicio es peor que no mostrar nada. Siempre se pide a la red primero;
el cache entra solo cuando se cae el wifi del lodge. Por lo mismo el SW
**no toca Firebase ni terceros** — los datos vivos nunca se cachean.

**Los íconos llevan versión en el nombre** (`icon-180-v3.png`, …). iOS y
el service worker guardan el ícono por URL: un archivo reescrito en sitio
NO se actualiza en un teléfono que ya tiene la app instalada. Al cambiar
el arte hay que subir el sufijo en los tres lugares —
`index.html`, `manifest.webmanifest` y el `CORE` de `sw.js` — y subir
también `CACHE` (`ata-handbook-vN`), sin lo cual el `activate` del SW no
descarta el bucket viejo. **Aun haciendo todo bien, un iPhone que ya tiene
la app en el home screen no relee el ícono: hay que borrarla y volver a
agregarla.** El contenido sí se actualiza solo.

El `maskable` es un archivo **propio**, con el lockup al 78 %: Android
recorta a un círculo del 80 %, así que reusar ahí el ícono `any` (como se
hacía hasta 2026-08-16) le comía los bordes a la marca.

**El arte es el telón de intro destilado** — ATA en sienna sobre una regla
dorada que mide justo el ancho de TOOLS, con las dos O dibujadas como
engranajes (v3, 2026-11; la v2 decía HANDBOOK). Se genera en la sesión, no en
el repo: un HTML de 1024 px con las mismas fuentes y el mismo engranaje del
sprite, capturado con Chrome headless y reducido con PIL (512/192/180; el
maskable con el lockup al 78 %). El favicon NO lo copia y sigue siendo la
"A.": a 16 px en una pestaña un lockup de tres partes es una mancha. Cada
contexto usa la marca que aguanta su tamaño.

---

## 3. Las cinco pantallas (topología)

Header común arriba: la marca **ATA Tools** en una línea y el selector de
idioma. Debajo, el **panel Hoy** (§3.9): fecha y servicio, frescura del sync
de PGO con su ↻, tres cifras tocables, cumpleaños y rush cuando corresponden,
y al pie la "ops-strip" con el **clima de terraza** (módulo `wx`, §3.2; el
panel de staffing sigue latente ahí). Después, la tira de tabs con íconos:

```
  ATA T⚙⚙LS                                          ES EN PT
╭─────────────────────────────────────────────────────────────╮
│ MAR 10 NOV · ● ALMUERZO                  ● HACE 25 MIN ↻     │
│ ┌───────────────┐ ┌───────────────┐ ┌───────────────┐        │
│ │      29       │ │       2       │ │       5       │        │  ← abren PGO
│ │   VIAJEROS    │ │    MENORES    │ │ RESTRICCIONES │        │    filtrado
│ └───────────────┘ └───────────────┘ └───────────────┘        │
│ (RUSH 6:30 4 · 7:30 6 · 8:30 4 · HOTEL AM 0 — desayuno)      │
│               ( CUMPLE HOY )                                 │
│ ───────────────────────────────────────────────────────────  │
│ 22° · ráfagas 53 km/h 15:00                         2.450 m  │  ← wx
╰─────────────────────────────────────────────────────────────╯
 (ícono)  (ícono)  (ícono)   (ícono)   (ícono)  (ícono)
  MENÚ    VINOS     PGO     COMANDE     CAFÉ    EXPERTO   (RECEPCIÓN)
                    (contenido de la tab activa)
```

**Los tips de vino ya no viven acá.** Hasta el 2026-08-16 `winetips`
ocupaba la ops-strip; desde entonces se aloja **dentro del listado de
platos**, justo antes de Principales (ver §3.1). El tip le habla al plato
que viene, así que se lee donde se está eligiendo qué recomendar. El
mecanismo que lo hace posible —mover un nodo con estado vivo a través de
un `innerHTML`— es el patrón **park/place** de §5.

| Tab | Propósito | Datos | PIN |
|---|---|---|---|
| **Menú** | Servicio del día (Almuerzo · Cena · Bar) con matriz de restricciones por plato, y **Estudio**: el menú en audio + buscador del ciclo + alérgenos (§3.4) | Original en el JS (`DISHES`, `BAR_DISHES`) + ediciones en Firebase `/menu_ediciones` (§3.7) · Estudio: Firebase Storage `estudio/` | — |
| **Vinos** | Ficha por vino + sub-vista "Maridajes generales" | Original en el JS (`WINES`, `GUIONES`) + ediciones en `/menu_ediciones` | — |
| **Café** | Manual de bebidas + modo servicio (mesero / barista) | Estático (`COFFEE_DATA`) + Firebase `/orders` | 555 (mesero) · 999 (barista) |
| **E-Check** | Comandera por mesa. **Dos vistas, a propósito distintas:** ingresar (fila de asientos, sin mapa) y entregar (la comanda completa ES el mapa de la mesa) | Firebase `/comandas/{date}/{id}` | 666 |
| **Viajeros** | Observaciones de dieta por hab, **transcritas verbatim** (los tags derivados quedan en la ficha, no en la portada) | Firebase `/viajeros/current` (read-only; escribe `scripts/sync_viajeros.py`) | — |
| **Checklist** | Tareas pre-servicio del equipo GEO (Montaje · Pasillo · Quincho) y del Bar, con marca, comentario y fotos. Visible desde el 2026-09-30 como sexta tab, sin destacar; antes era un botón sobre la fila y estuvo oculto desde el 2026-08-01. **Acceso oculto desde el 2026-11** (`hidden` en el botón): su lugar lo toma Experto; el módulo queda intacto | Firebase `checklist_*` | 9876 (editar) |
| **Experto** | Los estándares de comedor de la pauta de observación GEO: el servicio de cada GEO por servicio (Desayuno · Almuerzo · Cena, en fases con ancla y frase para memorizar) y lo general del equipo (presencia, salón, buffet). Modo Estudio / Servicio (§3.8) | Estático en el script · marcas en `localStorage` | — |
| **Recepción** | Guía de procedimientos del turno de recepción (primera área fuera de A&B): buscador transversal, checklist personal por procedimiento, tablas y plantillas. Séptima tab desde el 2026-10 (§3.6); **acceso oculto en producción desde el 2026-10-10**, visible en staging y local (`RC_TAB_ON` por host + `hidden` en el botón, §9), módulo intacto | Firebase **Storage** `recepcion/` (estático, detrás del gate) · marcas en `localStorage` | — |

Los datos del Café (módulo Service Mode) y los del E-Check tienen su
propia capa de Firebase. Del header, **staffing** escribe/lee Firebase; la
**ventana de tips de vino** es 100% estática (sin Firebase) y el **clima**
no toca Firebase tampoco: sale de Open-Meteo (§3.2). Los módulos
**Postres/86** quedaron latentes el 2026-06-22 (ver §4).

### 3.1 La vista Menú (rediseño del 2026-08-10)

Con el cambio de menú, el almuerzo pasó de 4 platos a **14** (buffet de 6
bandejas + sopa + 4 opciones principales + 3 postres). Un listado vertical
deja de servir a esa escala, así que la vista **corta primero por servicio**
y recién después se lee:

```
[ buscar plato, ingrediente o guion ]
 D1   D2   D3·hoy·   D4          ← en BAR se reemplaza por "Carta fija",
┌──────────────────────────────┐    del mismo alto: nada se mueve
│ ALMUERZO │  CENA  │   BAR    │  ← autodetecta por hora
└──────────────────────────────┘
    (sólo en BAR)  [COMIDA][TRAGOS]
BUFFET ──────────── 6 bandejas
  ┌ HOJAS ─┐ ┌ VEG.FIRMES ─┐   ← slots FIJOS: la bandeja no cambia,
  └────────┘ └─────────────┘      cambia el plato que la ocupa
SOPA DEL DÍA ─── (ancho completo)
─ TERROIR · tip de vino ────── ← hueco de winetips (park/place, §5)
PRINCIPALES ─ 4 · POSTRES ─ 3
```

El hueco de los tips cae **justo antes de Principales** en los dos
servicios: bajo la sopa en Almuerzo y bajo los miniplatos en Cena — misma
posición relativa. En **BAR no se muestra**, y es deliberado: esa carta no
tiene sopa ni principales donde anclarlo. En búsqueda tampoco.

**Dos ideas la sostienen.**

*La línea, no la lista.* El buffet es un objeto físico de seis bandejas en un
orden que no cambia nunca. Se dibuja como grilla de slots fijos (`BUFFET_SLOTS`)
en vez de como lista: el garzón aprende una vez dónde está cada bandeja y eso
queda cierto para siempre. Es el mismo movimiento que el mapa de asientos del
E-Check — espacializar en vez de listar.

*La matriz invertida — y por qué su control se retiró.* El PDF del asesor dice
"buscá tu plato y leé su fila de ✓/✗". La app respondía "decime la restricción
y la línea se apaga sola": el garzón prendía ejes en una lente —o tocaba
**"desde una hab"**, y `VJ_TAG_TO_AXIS` traducía los tags reales del viajero
a ejes— y los platos que no servían se atenuaban sin desaparecer.

**Esa lente se retiró de pantalla el 2026-08-17.** El owner reportó que en
servicio real prácticamente nadie la usaba, y ocupaba una fila entera de la
vista más cargada del programa. Quedó **latente** igual que Postres/86:
`menuLensHtml()` está intacta y reactivar son dos líneas descomentadas en
`menuRenderChrome`; `MENU_DIET_LENS` simplemente nunca se llena.

**Lo que NO se fue con ella, y es la mayor parte del valor:** la matriz sigue
leyéndose en cada plato. El `✓*` y el borde punteado de "sin dato" no dependían
de la lente — se pintan siempre. El `✓*` sigue siendo lo más útil de la
pantalla porque es una acción ejecutable ("sirve el pollo aparte"). Lo que se
perdió es el filtrado *interactivo*, no la información.

La lección vale más que el feature: la lente era una buena idea de diseño que
la operación no adoptó. Se mide en taps a hora pico (§11), no en elegancia.

**La regla de oro de la matriz** (vive entera en `dietVerdict` + `menuHasMatrix`):
`1` apto · `0` no apto · `'*'` apto con condición (obliga a tener su texto en
`dietNotes`) · **ausente = sin dato**. Un plato sin datos JAMÁS se pinta como
apto: se marca con borde punteado y "consultar cocina". Desde que entró la cena
(2026-11-03) almuerzo y cena tienen matriz completa en todos sus platos; hoy
aplica sólo a los ejes que el Guion de Bar no declara. Silencio significa apto
sólo donde hay matriz completa — por eso no existe un chip verde de "apto".
Si varios ejes de un plato tienen la **misma** nota `✓*`, la ficha abierta los
agrupa en una sola fila (la canasta de la cena explica cinco ejes con la misma
frase del librito).

**La cena (2026-11-03).** Misma gramática que el almuerzo, todo por posición
fija. Sección **Miniplatos para compartir**: la **canasta de pan** (una sola
para las cuatro noches: `fija:true`, `day:''`) y los 5 miniplatos por categoría
(`MINIPLATO_SLOTS`: vegano · dip · proteína de mar · proteína de carne ·
ensalada) — seis fichas, tres filas parejas de dos. Después Principales
(`PRINCIPAL_SLOTS`, los mismos del almuerzo: el "Vacuno" del documento de cena
es la "res" del de almuerzo) y Postres (`POSTRE_SLOTS`). En el código el curso
de los miniplatos sigue siendo `'Entrada'`: es el lugar que ocupan, y así
Comande, Experto y el editor no necesitaron un curso nuevo; sólo cambia el
rótulo (`secMiniplatos`). La canasta no tiene día: `menuRenderCena` la dibuja
todas las noches, la búsqueda la muestra en un bloque "Cena · Todas las noches",
el editor no le ofrece día ni posición, y `menuJumpTwin` no toca el riel al
abrirla. **Comande no lista miniplatos ni canasta** (decisión del owner): llegan
como set al centro de la mesa, nadie los pide uno por uno — mismo criterio que
el buffet; un ajuste va por el Special Request de entrada. Los documentos de
cena no traen maridaje: el de la cena es una **propuesta propia aprobada por el
owner** (2026-11-03) sobre los vinos incluidos, en un bloque aparte
(`MARIDAJE_CENA`, id → `{wines, why}`) que `menuToDish` aplica sólo a la cena.
Los platos 2026 del almuerzo siguen sin vino. Después se edita desde la ficha
como cualquier maridaje (§3.7).

**El aviso de la carta nueva (2026-11, caduca el 30-11).** Dos piezas, una vez
por aparato y sólo en los que ya habían entrado (`ata.gate.v1`): (1) en el
primer arranque, el telón de intro no se levanta solo — suma debajo de la marca
«Ya están disponibles los nuevos platos de la cena, con una amplia propuesta de
maridajes» y espera un toque en cualquier parte; el botón «Ver la cena» lleva a
Menú › Cena (`menuIrACena`). Marca `ata.aviso.cena2026`. (2) Una hoja con doble
filete dorado arriba de la cena (`menuAvisoCena`, primera pieza de
`menuRenderCena`), que se queda hasta la × (`ata.aviso.cena2026.hoja`) y es la
que ve quien tiene la PWA abierta desde antes. Texto sólo ES (interno), sin
color nuevo. Pasada la fecha no se dibuja nada: retirar en la próxima pasada.

**El bar absorbió Cocktails.** Toda la carta de bar (comida + tragos) vive en el
segmento BAR; la tab Cocktails desapareció de `.main-tabs` (de 7 a 6 tabs) y
`setTab('cocktails')` quedó como alias que entra a BAR › Tragos.
`renderCocktails()` no cambió: sólo cambió de casa.

**Mapa de mesa (E-Check).** La pantalla activa de la comandera es un
**diagrama espacial**: los comensales se eligen tocando su asiento en un
plano de la mesa, no una fila de números. `seatConfig = { shape, hasHead }`
en cada mesa define la forma (`rect` / `round` / `couple`) y si hay
cabecera; se ajusta en vivo desde el ⚙ del mapa. La geometría la calcula
`comandaSeatLayout(diners, shape, hasHead)` (coordenadas 0–100 %):
numeración horaria con asiento 1 = cabecera (si hay) o el de tu izquierda.
**El n° de asiento ES el `dinerN`** — el mapa solo cambia la presentación,
no la identidad del item, así que el motor de pedidos/batches/tally queda
intacto. La "comanda completa" es ahora una **vista única** (sin toggle):
tira de totales por producto para cocina + detalle por asiento con las
notas/pedidos especiales siempre visibles y sin hora de envío.

**El riel de días es `D1..D4` plano, sin JS.**
Desde que cocina sincronizó los dos ciclos (22-09-2026) el almuerzo y la cena
comparten numeración de documento, así que los botones estáticos del HTML sirven
igual en los dos servicios. Entre agosto y septiembre de 2026, mientras los
ciclos corrían desfasados, el riel se re-rotulaba y se reordenaba por servicio y
llevaba un pie que explicaba por qué el mismo día se llamaba distinto en cada
uno; todo eso se retiró.

**La cena va corrida un día (2026-11-11).** Cocina corrió la cena: el menú de
cena N se sirve el día N+1 del ciclo (el 12-11, D4, va la cena 3; el 13-11, D1,
la cena 4). El almuerzo no se movió. El riel sigue siendo el día del ciclo, igual
para los dos servicios, y es la traducción documento → app la que se corre:
`MENU_CENA_OFFSET = 1` se suma a `MENU_CYCLE_OFFSET` en `menuDocDayToApp` sólo
para los platos de cena, que entran a `DISHES` con su `day` ya corrido. Por eso
riel, halo, Comande y Experto no necesitaron cambios. `docDay` conserva el menú
de cocina; Estudio, cuyos audios se nombran por ese número, lo traduce de vuelta
(`estOffset`, `estDocDay`, `estAppDay`): el D4 de cena abre `dia3-cena`.
`menus.html` hace lo mismo (`CENA_OFFSET`, `docDe`). Si cocina vuelve a
sincronizar, son dos ceros. **Ojo** (la primera versión, del mismo día, lo hizo al
revés: dejaba los días y movía el "hoy", así que hoy mostraba la cena 4).

### 3.2 Clima de terraza (módulo `wx`)

Primer elemento bajo el header, **una sola línea**, visible desde
cualquier tab:

```
22° · ráfagas 53 km/h 15:00                          2.450 m
```

**No muestra "el clima": muestra el pico de ráfaga de la ventana de
almuerzo.** El almuerzo se sirve en la terraza y lo que arruina un montaje
no es el frío sino la ráfaga, que en San Pedro tiene una curva diaria muy
marcada — entra pasado el mediodía. El dato accionable es *cuánto va a
soplar entre las 12 y las 16, y a qué hora*, no la temperatura.

| Decisión | Por qué |
|---|---|
| **Open-Meteo**, sin API key | Único tercero fuera de Firebase. CORS abierto y sin registro: en una app sin build step, una key quedaría visible en el HTML o exigiría un proxy. |
| Umbrales **30** (gold) / **45** km/h (coral) | Bajo 30 la ráfaga ni se nombra: la línea dice temperatura y viento. Aparece algo que leer sólo cuando hay algo que decidir. |
| Los dos datos **se turnan**, no compiten | En calma manda el viento actual; con ráfaga sobre umbral ella toma el lugar. Además es lo que hace que la línea entre en el ancho de un iPhone. |
| Si el servicio de hoy ya pasó, muestra **mañana** | A las 18:00, saber que hubo viento a las 14:00 no sirve para montar nada. Corta en `nowHour >= WX_LUNCH_TO`. |
| Altitud **fija** (2.450 m), no del pronóstico | Es un dato del lodge: se muestra siempre, aun sin red. Open-Meteo reporta 2.444 m para la celda, lo que la confirma. |
| Cache en `localStorage`, 20 min | Evita pegarle a la API en cada carga y sobrevive cortes cortos. |

**Alto fijo, no negociable.** El bloque vive **arriba de `.main-tabs`** y
los datos llegan por red *después* del primer paint. Sin alto reservado,
las tabs saltan bajo el dedo del garzón justo al llegar el pronóstico —
pasó, medido en 23 px. Se verifica midiendo el Y de `.main-tabs` en los
estados *cargando · sin red · calmo · ojo · alerta*, más el peor caso de
largo (ráfaga de 3 dígitos + "mañana"): debe ser idéntico en todos.

Si Open-Meteo cae, el módulo se apaga solo (`WX_ERROR`) y el resto de la
ops-strip queda intacto. Estado en STATE TOP (`WX_LAT`, `WX_ALT_M`,
`WX_GUST_*`, `WX_LUNCH_*`, `WX_DATA`); sin Firebase.

---

### 3.3 Comande: dos vistas para dos trabajos (2026-09-16)

El módulo es un **borrador ágil**, no un POS: nada se envía a un sistema de
caja. Sirve para anotar ordenado y para bajar los platos correctos. De ahí que
se mida en una sola métrica —**taps y scroll a hora pico**— y que la misma mesa
se dibuje de dos maneras distintas, cada una para su trabajo.

**Ingresar: fila de asientos, sin mapa.** El mapa espacial costaba 291 px
medidos a 390 px —más de un tercio del alto útil del iPhone— para resolver algo
que una fila de números resuelve en 51. La fila va **arriba del buscador y del
catálogo**: elegir a quién le estás anotando es lo primero que se hace. Con el
catálogo comprimido (ficha de 66 px a 46 px) la vista entera pasó de **859 px a
462 px**: entra sin scroll.

**Entregar: la comanda completa ES el mapa.** Los platos y sus indicaciones
cuelgan del asiento que los pidió, del lado de la mesa donde esa persona está
sentada. Se mira una vez y se entrega, sin tocar nada.

Tres decisiones que conviene no revertir por accidente:

- **Los botones de la fila son los MISMOS `.cmd-seat` del diagrama**, con la
  misma clase y el mismo `data-seat`. No es cosmético: `comandaPatchSeatBadges`
  los alcanza sin saber en qué vista está, y el contador se parcha in-place.
- **El diagrama usa grid de tres bandas, no globos en x/y absolutos.** Con
  posiciones exactas, dos vecinos de una mesa redonda se pisan el texto y el bug
  aparece sólo con ciertos números de comensales. El grid conserva lo que
  importa —de qué lado estás y en qué orden— y hace el solapamiento imposible.
- **La indicación especial nunca se esconde ni se resume.** Es la razón por la
  que la vista de entrega existe. Los nombres de plato tampoco se truncan.

**Cambiar de puesto** es UNA primitiva, intercambiar, porque cubre los dos casos
reales: dos que se cambian entre sí, y uno que se corre a una silla vacía
(intercambiar con vacío = mover). El asiento activo sigue a la **persona**, no al
número.

### 3.4 Estudio: el menú en audio (2026-09-25)

Para que un GEO nuevo aprenda los platos del ciclo **escuchando**, y para
verificar un ingrediente o un alérgeno en segundos. Es contenido permanente: el
ciclo de 4 días se repite y el equipo rota. El contenido (guiones, voz, marcas
de tiempo) se genera fuera del repo, en la máquina del owner; el módulo sólo
consume `indice.json`, los `.mp3` y sus `.json` de marcas.

**Dónde vive: cuarto segmento de Menú, no una tab.** `ALMUERZO · CENA · BAR ·
ESTUDIO`. Es contenido del menú, y la tira de tabs se recortó a 5 a propósito
(al ocultar Rol) para no cruzarse con la isla del selector de idioma. Segundo
nivel `Escuchar · Alérgenos`, igual que `Comida · Tragos` en BAR. Y acceso
transversal: cada ficha de plato de almuerzo o cena tiene **Escuchar**, que
salta al segundo exacto de ese plato en su audio. La barra de búsqueda de Menú,
con Estudio activo, busca en los platos del ciclo (`indice.json`): una sola
caja, que cambia de alcance con el segmento.

**El método manda sobre el diseño.** Cada plato se dice tres veces con pausas
reales, cada 4 platos hay un repaso con silencio para responder, y al final
queda sólo la lista de nombres. El silencio es la parte que enseña, así que:
el texto del plato **no se ve durante un repaso** (ni en la prueba final);
**no hay +10 s ni barra arrastrable** (sólo −10 s y velocidad); **ver texto
viene apagado**. Tocar una fila es un gesto, no autoplay: salta y suena. Llegar
desde el buscador deja el audio en pausa en el plato.

**Almacenamiento: Firebase Storage, NO el repo.** Los mp3 son ~38 MB (a 64 kbps
mono) y cambian con cada carta. En el repo, cada deployment de Vercel los
copiaría enteros (la lección de §12 que costó la cuota), y `.vercelignore` ya
excluye `*.mp3`: ni siquiera se desplegarían. Storage además deja el contenido
**detrás del gate**: las reglas piden auth y cada pedido lleva el token de la
sesión (`Authorization: Firebase <idToken>`), mientras que todo lo estático del
repo —`index.html` incluido, con sus recetas y proveedores— es público para
quien tenga la URL.

```
estudio/indice-2026-11.json                 los platos (id d{día}{a|c}-{orden})
estudio/audio/dia{N}-almuerzo.mp3           un audio por servicio (8)…
estudio/audio/dia{N}-cena-2026-11.mp3       …con el sufijo del ciclo si cambió
(.json al lado de cada mp3)                  sus marcas {duracion, marcas:[{id,tipo,inicio,fin}]}
```

En `localhost` el módulo lee la misma estructura desde `/estudio-local/`
(ignorada por git y por Vercel): QA con los audios reales sin subirlos a ningún
lado.

**Válvula `EST_STORAGE_ON`** (STATE TOP de `index.html`). **Encendida desde el
2026-09-25.** En `false`, Estudio no pide nada a la red fuera de localhost: dice
"todavía no está publicado" y no ensucia la consola — la salida de emergencia.

**Estado de Storage (2026-09-25):** proyecto en plan **Blaze** ("Mi cuenta de
facturación", CLP, con presupuesto); bucket `explora-cafe-orders.firebasestorage.app`
en **US-EAST1** (ubicación sin costo, la más cercana a Chile de las tres; es
permanente); reglas y CORS de abajo aplicados; 17 archivos (37,65 MiB) en
`estudio/`. Verificado desde afuera: sin sesión, 403; preflight de CORS desde
staging, 200. Así se armó, por si hay que rehacerlo:

1. Consola de Firebase → Storage → *Comenzar*. Firebase exige el plan
   **Blaze** para Storage; con ~38 MB y el tráfico del equipo queda dentro de la
   cuota sin costo, pero la tarjeta la pone el owner.
2. Reglas de Storage (copiar sobre las vigentes, nunca de memoria — §4.3):
   ```
   rules_version = '2';
   service firebase.storage {
     match /b/{bucket}/o {
       match /estudio/{todo=**} {
         allow read: if request.auth != null;   // → auth.uid === '<uid>' cuando RTDB cierre por uid
         allow write: if false;                  // se sube desde la consola
       }
     }
   }
   ```
   **La primera línea, `rules_version = '2';`, no es decoración.** Sin ella las
   reglas corren en versión 1, que prohíbe listar: el `?prefix=estudio/audio/`
   de `estListar()` responde 400 y Estudio dice "Sin conexión, y este audio no
   está descargado" con red y con los archivos en su lugar (almuerzo y cena).
   Se perdió al pegar el bloque de `viajeros_fotos/` (2026-11) y se repuso el
   2026-11-09. Al tocar las reglas: copiar las vigentes enteras, línea 1 incluida.
3. CORS del bucket (el `fetch` con header de auth hace preflight). `origin: *`
   es deliberado: la seguridad la ponen las reglas, no el origen, y así también
   funcionan los previews por commit, que no tienen URL fija.
   ```bash
   echo '[{"origin":["*"],"method":["GET"],"responseHeader":["Authorization","Content-Type","Content-Length"],"maxAgeSeconds":3600}]' > cors.json
   gcloud storage buckets update gs://explora-cafe-orders.firebasestorage.app --cors-file=cors.json
   ```
4. Subir `indice.json` y `audio/*` a la carpeta `estudio/` desde la consola.
5. `EST_STORAGE_ON = true` → staging → QA en iPhone → main.

**Cambiar de ciclo: archivos nuevos AL LADO, y una constante.** El bucket es
uno solo para producción, staging y previews. Si un ciclo nuevo se sube encima
con los mismos nombres, producción cambia de audio el mismo minuto, aunque su
Menú siga mostrando la carta anterior (pasó a revisión el 2026-11-09, con la
cena 2026 en staging y la de 2025 en producción). Por eso cada ciclo se sube
con sufijo —`estudio/indice-2026-11.json`, `estudio/audio/dia{N}-cena-2026-11.mp3`
y su `.json`— y el código dice cuál lee (`EST_INDICE` y `estArchivo()`, STATE
TOP). Staging se prueba con los archivos nuevos mientras producción sigue con
los viejos; el merge a main cambia los dos a la vez. Los archivos del ciclo
anterior se borran de Storage sólo después de ese merge. Receta: regenerar
(`gen_guiones.py` → `generar_audio_menu.py`), recodificar a 64 kbps mono, subir
con el sufijo nuevo, cambiar las dos constantes. Un audio que falta no rompe
nada: el reproductor lo dice y muestra los platos con su texto. Un teléfono que
había descargado el ciclo anterior ve el nuevo como «Descargar» (otra clave de
cache); la descarga vieja queda huérfana en `ata-estudio-v1` hasta que se
limpie.

**Carga en background, cero costo en el arranque.** Nada se pide al abrir la
página. El índice (~90 KB) se baja la primera vez que se entra a Estudio y queda
en cache (búsqueda y alérgenos funcionan sin señal). Las marcas, sólo las del
audio abierto. El audio se baja entero a un Blob al abrir su servicio: el salto
a un segundo y el loop quedan exactos en cualquier servidor (el `http.server`
de QA no sirve rangos) y no dependen de la red una vez cargado. Un listado
previo de la carpeta evita pedir —y loguear 404 de— lo que no se subió.

**Offline: descarga explícita, no precache.** Botón por servicio →
Cache API, bucket `ata-estudio-v1`. El service worker sigue siendo network-first
y **no** precachea audio; sólo aprendió dos cosas: no borrar los buckets
`ata-estudio-*` al activarse (un deploy no puede llevarse las descargas del
garzón) y no meter `/estudio-local/` en el cache del core. La clave del cache es
una URL lógica del propio origen, no la de Storage: el token cambia cada hora.

**Alérgenos: una fuente, la matriz.** Almuerzo y cena leen la **matriz del
Handbook** (verificada contra el asesor, con sus notas de condición). El almuerzo
se cruza por **posición fija** (orden 1-6 bandejas, 7 sopa, 8-11 principales,
12-14 postres) **más** parecido de nombre; la cena 2026 trae en el índice el id
de su ficha (`hb`) y se cruza exacto, exigiendo además el mismo nombre. Los dos
fallan cerrado: un índice de otro ciclo nunca presta la matriz de otro plato.
Medido: 56/56 almuerzo, 52/52 cena. Sin dato ≠ apto, y no hay verde. Cuando la
ficha del Menú es **más permisiva** que el índice, el plato sale "con condición"
y la discrepancia escrita (hoy: Membrillos y Piña, veganos según la ficha, no
aptos según el índice). La cena 2026 **no trae lista de alérgenos**, sólo la
matriz de 9 ejes: el índice marca `alergenos_parcial`, la lista sale de los ejes
que nombran sustancia (mariscos, frutos secos, gluten, lácteos) y para pescado,
huevo, soya, sésamo, mostaza y alcohol la vista de alérgenos dice **"sin dato —
consultar cocina"** (plegado, contado), nunca "no lo lleva".

**El ciclo de cena 2026 (2026-11-09).** Fuente en `audios-menu-2026/` (al lado de
la del ciclo anterior, que queda de archivo). Lo único escrito a mano son los
textos narrados (`datos_cena_2026.py`); nombre, posición, matriz, condiciones y
vinos salen de `cena_handbook.json`, exportado del `index.html`, así que el audio
no puede contradecir a la ficha. Cada noche: la **canasta** al comienzo (en los
cuatro audios: repetición espaciada gratis), los 5 miniplatos, 4 principales y 3
postres; repasos cada 4; la prueba de nombres; y después un bloque nuevo,
**maridaje** (tipo `maridaje` en las marcas): suena el plato, "¿con qué vino?",
4 s de silencio y el vino con su porqué. Es recuperación activa, así que el texto
no se ve ahí, igual que en un repaso. "Escuchar" en la canasta abre la noche que
el Menú tiene a la vista. El almuerzo no cambió (ya era el de 2026).

**Idioma: sólo ES, marcado como interno.** Decisión del owner: el módulo es para
el equipo y el contenido está en español. Las claves `est*` existen sólo en
`UI.es`; `t()` cae a ellas desde EN/PT sin error.

**Pendientes del contenido** (en `datos_dia*.py`, fuera del repo): la
descripción de la César no dice que el pan gratato lleva maní (el alérgeno sí
está listado; el Handbook lo corrigió el 2026-09-07); `apto_condicional` no trae
el texto de la condición (hoy sale de las notas del Menú); el `LEEME` habla de
"los tres del charqui" y sólo uno lleva charqui.

### 3.5 Quincho: las mesas del evento (piloto, armado en la página desde 2026-09-30)

El quincho es periódico y tiene reparto de mesas. Hasta el 21-09 se armaba con
una carpeta fuera del repo: el Reporte Geos transcrito de un PDF, un optimizador
con los viajeros escritos a mano y tres generadores. Desde el 2026-09-30 **todo
vive en la página**, en PGO → Quincho (tercera vista, siempre presente):

| Paso | Quién | Qué pasa |
|---|---|---|
| Armar | cualquiera, sin clave (desde 2026-10-12) | noche, mesas, puestos, cabeceras; los grupos que no caben van unidos solos, cualquier familia puede pedir mesa propia; el **salón es editable** mesa por mesa (abajo) → **Proponer** calcula sobre `/viajeros/current` y muestra un **borrador** |
| Ajustar | cualquiera | en el borrador se mueve gente sin escribir nada; **Ajustar salón** vuelve al formulario |
| Publicar | cualquiera | PUT de `/quincho/current`; desde ahí lo ven todos los teléfonos |
| Servicio | cualquiera | buscar por hab, apellido, grupo o mesa; mover de mesa con su hab; marcar «no va» |
| Borrar | cualquiera | **Borrar quincho**: confirmación en pantalla (ofrece bajar el Excel antes); DELETE de `/quincho/current`, la copia local de cada teléfono cae en su próximo fetch. Sin esto, la purga lo borra a los 2 días de la fecha |
| Vista anfitrión | cualquiera | (desde 2026-11-21) pantalla completa para la tablet de la entrada: el viajero dice su nombre (cualquier parte, en cualquier orden, sin tildes) o su habitación y aparece su mesa grande, con su posición y con quién se sienta; sin búsqueda muestra el listado por habitación o por mesa, y la tira del salón filtra por mesa. **Sólo consulta**, dato vivo (el tick de 30 s la repinta si algo cambió, sin tocar el campo de búsqueda) y sin señal sigue con la copia local |
| Recalcular | cualquiera | entra quien llegó, sale quien se fue, lo movido a mano (`mov`) se respeta y el resto se queda salvo ganancia clara; dice qué carteles reimprimir |
| Papel | cualquiera | **Carteles** (carta plegable desde 2026-11-21 —el A4 salía cortado en la impresora del lodge—, logo como máscara de color elegible), **Listado** (DOS hojas carta desde 2026-11-21: por habitación en tres columnas, y el salón dibujado + plano por mesa; si no alcanza, el contenido se achica, nunca sale una tercera hoja) y **Excel** (.xlsx generado en el navegador, sin dependencias: zip sin compresión + CRC32) |

**El salón, mesa por mesa (desde 2026-11-21).** El caso que lo pidió: un
grupo de 8 con dos mesas unidas y 61 personas para 10 mesas de 6 (60 puestos).
Faltaba uno, Proponer se frenaba, y la única salida era subir a 7 los puestos de
TODAS las mesas: el cálculo cerraba una y apretaba las demás a 7. Dos cambios:

- **El salón del armado es editable.** Debajo de mesas/puestos/cabeceras va la
  fila del salón; tocar una mesa abre su editor: puestos −/+, unir con la de
  al lado (← / →), separar, y reservarla para un grupo. El editor tiene siempre
  los mismos controles (los que no aplican, apagados), así que pasar de una
  mesa a otra no mueve nada bajo el dedo. Estado: `cfg.layout = [{fisicas,
  extra, reservada}]`; los puestos de una mesa son `fisicas·base + cabeceras (si
  van unidas) + extra`, así que cambiar la base no borra lo editado. Sumar o
  quitar mesas es al final de la fila; **rehacer** vuelve al automático
  conservando las mesas propias. Una reserva por grupo: reservarle otra mesa le
  quita la anterior. El salón editado viaja en `salon.layout` y se reusa al
  rearmar la MISMA noche.
- **Si faltan puestos, avisa y frena** (decisión del owner: nada de silla extra
  automática): «falta 1: subí puestos en alguna mesa del salón». También frena
  si un grupo reservado no cabe en su mesa o si un grupo no cabe en ninguna
  mesa libre.
- **Se usan todas las mesas, parejo.** Antes cada mesa en uso costaba `mesa: 4`
  y una vacía no costaba nada: al sobrar puestos, convenía cerrar una. Ahora
  no hay castigo por mesa y los huecos al cuadrado cuentan también en la mesa
  vacía, con peso `vacio: 1,5` (con 0,5 la afinidad dejaba mesas de 5 junto a
  mesas de 7). Con los datos del 21-11: 6+1 en una mesa → 7-6-6-6-6-6-6-6-6-6;
  todas a 7 → 6-6-6-6-6-6-6-6-6-7; una familia más sin exploración compartida
  que el reparto viejo (10 contra 9). Si sobran muchas mesas, se bajan
  **Mesas en el salón**: las que están, se usan. `quincho.py` lleva el mismo
  cambio.

**Sin clave desde el 2026-10-12.** Armar, recalcular y borrar pedían el PIN
de supervisor (una vez por sesión); el owner lo quitó por fricción. La puerta
que queda es el gate de entrada (§4.4), igual que para el resto de la app, y
Borrar conserva su pantalla de confirmación.

El PC queda para una sola cosa, una sola vez: la regla `quincho` en la consola
de Firebase. `scripts/quincho.py` queda de **respaldo** (mismo cálculo en
Python, planilla y carteles desde la línea de comandos); el cálculo oficial es
el de la página. Probado: con los mismos datos, las dos implementaciones dan
las mismas mesas y las mismas métricas. Si divergen, manda la página.

La vista usa el mismo buscador y numpad que Viajeros; la tira del salón va en
orden físico y el ancho de cada casilla sigue a las mesas físicas unidas. En la
ficha de Viajeros aparece el chip «quincho · mesa N». La nota de cada mesa («por
qué están juntos») se escribe al publicar: después de un movimiento a mano
puede quedar vieja hasta el próximo Recalcular.

**El criterio, y cómo se calibró.** Afinidad = exploraciones compartidas con
nombre, turno y día exactos (HOTEL no cuenta), con peso `1 + 2·½^días`; mismo
lugar y turno en otro vehículo (`Astronomia` vs `Astronomia-2`) cuenta a 0,35.
Se probó contra el reparto hecho a mano del 21-09, y eso corrigió dos veces el
objetivo:

1. Idioma y edad pesaban demasiado y el cálculo cambiaba vínculos por idioma:
   salía con MENOS afinidad que el reparto a mano. Ahora sólo desempatan.
2. Sumando afinidad parejo, juntaba todos los vínculos en pocas mesas. Cada
   unidad suma ahora la **raíz** de lo que comparte con su mesa: pasar de nada a
   algo vale más que de mucho a más. Resultado: 8 unidades sin nadie con quien
   compartió algo, contra 10 del reparto a mano, con las mismas mesas sin vínculo.

El óptimo es estable: mismas mesas con cualquier semilla y de 300 a 3000 intentos.
(Esa calibración es anterior al reparto parejo del 2026-11-21, ver arriba: el
castigo por mesa en uso ya no existe y el hueco pesa 1,5.)

**Sin red.** El service worker no cachea Firebase (§2.1), y en el quincho la
señal se cae: el doc se copia en `localStorage` (`ata.quincho.v1`) y la vista
arranca desde ahí aunque Viajeros no cargue. Un movimiento que no se guardó se
deshace en pantalla, con aviso.

**La guía de servicio vive en el Checklist**, hoy sin acceso (la tab se ocultó
en 2026-11 al llegar Experto; decisión del owner: oculto del todo), sección Quincho del equipo GEO
(Antes · Recepción · En mesa · Show), sólo en español como todo lo operativo.
Lo que se marca son tareas; el contexto de cada hito es la `nota` del momento
(campo nuevo de la estructura, editable desde el editor con PIN), y `destaca`
la pinta como la ventana ámbar del impreso. Para que la sección llegue a un doc
de estructura ya editado por el supervisor se sumó `chkSumarFaltantes`: agrega
por CLAVE lo que el seed tiene y el doc no, porque la `version` la sube cada
guardado y ya no sirve para migrar. El Quincho del Bar (stock del bartender) no
se tocó.

**Privacidad.** Nombres con su habitación, igual que Viajeros y detrás del mismo
gate. La planilla, los carteles y los JSON de roster están en `.gitignore`; el
doc de la base y las copias locales se borran solos a los 2 días del evento.


### 3.6 Recepción: la guía de procedimientos del turno (2026-10)

**La primera área fuera de A&B.** Desde octubre de 2026 el owner también
trabaja en recepción, y la guía —diez procedimientos, once tablas de consulta,
seis plantillas de correo (rellenables desde Viajeros desde 2026-11-27)— se consulta de pie en pleno check-in, con una mano, o
en el PC al lado de Opera Cloud. Cada consulta tiene que resolverse en segundos,
así que el módulo se ordena alrededor del **buscador**: de "tax type" o "HTLND"
al paso exacto, con scroll y resaltado. Enter abre el primer resultado.

**Dónde vive: séptima tab, al final.** Se evaluó un selector de área (A&B ·
Recepción) que cambie toda la tira; escala mejor, pero hoy sumaría un control
visible para todo el equipo A&B por un área que usa una sola persona. Cuando
llegue una segunda área, esto se promueve a selector. Dos detalles:

- **El aparato recuerda si quedó en Recepción** (`ata.recepcion.abierta`): el PC
  de recepción abre directo en la guía. Salir a otra tab lo olvida.
- **La ops-strip se colapsa como en Checklist** (clima y reparto del salón no le
  sirven a la recepción), y `setTab` compensa el scroll para que la tira de tabs
  no salte bajo el dedo. Desde el tope de la página no hay scroll que compensar:
  ahí sube 34 px, igual que al entrar a Checklist.
- **Costo conocido:** con siete tabs la tira ya no entra en una fila a 375 px
  (con seis medía 338 de 343): en el teléfono RECEPCIÓN cae sola a una segunda
  fila. Comprimir para que entre exigiría un padding de ~2 px por tab.

**Cuatro vistas.** Inicio (chips de turno + lista por `orden`, con la marca de
preliminar y el avance del checklist) · Procedimiento · Referencia · Plantillas.
Un solo buscador estático arriba, fuera de `#rc-root` (no pierde el foco), que
cambia de alcance con la vista: en Inicio busca en todo a la vez; en
Referencia filtra filas; en Plantillas filtra grupos. Escribir con un
procedimiento abierto vuelve a los resultados: el buscador salta niveles.

**El contenido NO está en el repo, y es deliberado.** Son procedimientos de
garantías en Transbank, códigos internos, los correos del personal del reporte
semanal y 91 capturas de Opera/PGO. El repo de GitHub es **público** y Vercel
sirve los estáticos **sin sesión** (medido: `ARCHITECTURE.md` responde 200 en
producción), así que cualquier archivo del repo es público. Va en **Firebase
Storage**, igual que los audios de Estudio (§3.4), detrás de reglas que piden
auth: cada pedido lleva el token del gate. No va en RTDB: es contenido estático
que cambia cuando el owner regenera el índice, no estado compartido.

```
recepcion/indice.json      procedimientos, tablas y plantillas (~156 KB)
recepcion/img/*.webp       91 capturas, con los datos de viajeros tapados (~1,6 MB)
```

La fuente (`procedimientos/*.md`, `referencia.md`, `plantillas.md`) y
`gen_indice.py` viven **fuera del repo**, en la máquina del owner. `.gitignore`
y `.vercelignore` cierran `recepcion/` y `recepcion-local/` por si alguien los
copia a la raíz. En `localhost` el módulo lee la misma estructura desde
`/recepcion-local/` (ignorada): QA con el contenido real sin subirlo.

**Publicar (una vez):** en la consola de Firebase → Storage → *Rules*, sobre las
reglas vigentes —copiadas de la consola, nunca de memoria (§4.3)— agregar junto
al bloque de `estudio/`:

```
match /recepcion/{todo=**} {
  allow read: if request.auth != null;
  allow write: if false;                  // se sube desde la consola
}
```

El CORS del bucket ya cubre todo el bucket (§3.4, paso 3). Después, en *Files*,
crear la carpeta `recepcion/`, subir `indice.json`, y adentro `img/` con las 91
capturas. Comprobación desde afuera, sin sesión: `recepcion/indice.json` debe dar
**403**.
**Publicado el 2026-10-05:** regla aplicada, `indice.json` + 91 capturas subidas;
verificado sin sesión (403 en índice, captura y listado) y con sesión en staging
(lista y capturas cargan). Válvula `RC_STORAGE_ON` (STATE TOP): en `false`, fuera de localhost el
módulo no pide nada y dice "todavía no está publicada".

**Actualizar el contenido (seguido):** regenerar `indice.json` y subirlo encima
con el mismo nombre (y las capturas nuevas). No se toca código. El índice se pide
**siempre primero a la red** (`no-store`) y el Cache API es el respaldo; si el
texto cambió respecto del guardado, las capturas se vuelven a bajar en segundo
plano (una pudo cambiar con el mismo nombre). Una recarga normal ya muestra la
versión nueva, sin borrar datos del navegador. Verificado: cambiar un paso,
regenerar y recargar → texto nuevo, cache actualizado, 91 capturas re-pedidas.

**Offline: precache completo, no descarga explícita.** A diferencia de Estudio
(38 MB de audio → botón por servicio), acá son ~1,8 MB: la primera vez que se
abre el módulo se guarda todo en `ata-recepcion-v1`, en paralelo y sin bloquear
nada, con una línea al pie que dice cuánto queda guardado. El service worker no
lo ve (Storage es otro origen) y sólo aprendió a no borrar `ata-recepcion-*` al
activarse. Verificado cortando el servidor: índice desde el cache, búsqueda y las
31 capturas de Night Audit funcionando.

**Seguridad del render.** `gen_indice.py` escribe `html`, `intro`, `nota` y las
celdas de las tablas ya escapados y con sólo `<strong> <em> <code>` (ojo: no sólo
`html`, también esos tres). Igual pasan por `rcHtml()`, que reconstruye el HTML
desde un `<template>` inerte con esa lista blanca y **sin atributos**. Todo lo
demás —títulos, `alt`, columnas, plantillas— entra con `rcEsc()`. Probado con
`<b>`, `<img onerror>`, `<a href="javascript:">` y `<script>` en cada tipo de
campo: los de texto se ven literales y no se ejecuta nada.

**La búsqueda usa la normalización del generador, no otra.** `rcNorm()` replica
`normalizar()` de `gen_indice.py` (minúsculas, NFD sin `Mn`, sin marcas de
markdown, espacios simples) y los términos se cruzan con AND. Pasos, filas y
plantillas traen `busqueda`; **ojo y pendientes no**, y se normalizan en el
cliente con esa misma regla — sin eso "luna de miel" no aparece (vive en un Ojo).

**Checklist de pasos: personal, nunca Firebase.** `localStorage` por
procedimiento (`ata.recepcion.pasos.{id}`). Cada marca guarda la **huella del
texto** del paso: si el owner corrige un paso, esa marca cae sola y las demás
quedan. Se parcha en sitio, sin re-render.

**Pendientes ≠ pasos, a la vista.** Los pasos son números en círculo; *Ojo* es
una franja coral sólida; *Pendientes* es borde punteado, itálica, un "?" y la
leyenda "dudas abiertas · no son reglas" (el punteado es el "sin dato" del
programa, §3.1). En los resultados de búsqueda un pendiente también sale
punteado. Un pendiente leído como regla termina en un error frente al viajero.

**Capturas.** Carga diferida (`IntersectionObserver`) desde el cache o la red,
como blob (Storage pide el header de auth: no sirve un `<img src>` directo). Se
muestran a su ancho natural, nunca agrandadas. Las medidas se guardan
(`ata.recepcion.dims`) para reservar el hueco con `aspect-ratio` y que nada se
mueva al cargar; llegando desde el buscador, el elemento buscado se sostiene a un
quinto de la pantalla hasta que el usuario toca. **Visor**: ajustado al abrir; un
toque pasa a tamaño real con el punto tocado al centro (en `pm-11` se lee "Rate
Code HOU" y "0.00" en un 375 px) y se recorre dentro del visor, sin scroll
lateral de página. Controles abajo, al alcance del pulgar.

**PC ancho: una sola columna, a propósito.** `.app` mide 960 px como máximo:
partirla en pasos + captura dejaría las capturas de Opera a ~400 px, ilegibles.
En una columna van a su ancho natural hasta ~900 px, y en el PC el Handbook
comparte pantalla con Opera, así que ese es el ancho real.

**Idioma: sólo ES, marcado como interno.** Mismo criterio que Estudio y todo lo
operativo: claves `rc*` sólo en `UI.es`, `t()` cae a ellas desde EN/PT.

**Un solo cruce con Viajeros: las plantillas de correo (2026-11-27).** El resto
del módulo no lee ni muestra datos de viajeros. La vista Plantillas sí, y
**sólo lee**: funciona como las Notas de check-out de la consola local `ata-tools`
(elegir, rellenar con el dato de PGO, editar a mano, copiar), sin PDF porque es
un correo. El contenido son las seis versiones de *Transfer de llegada* (a la
agencia y al viajero × ES/PT/EN) de `plantilla de contacto viajeros.pdf`, que
ya estaban en `plantillas.md` desde el 2026-10-05 con las erratas corregidas
("viajantes", "no dia", sin el "a las 10:00 am" del PT, y la versión ES "de
forma excepcional" de las páginas 3-4). El correo "Dear all… survey" del
comienzo del PDF no se incluyó (decisión del owner): no es de contacto.

- **Selector "Llegada".** Una opción por party de quienes llegan hoy (`habs` con
  `in` de hoy: `travellersInhouse` ya los trae antes del check-in) y mañana
  (`doc.llegadas`, §4.2), agrupadas por día. Party = el `grupo` de PGO en
  formato título; sin grupo, se agrupa por hab (o por persona) y vale el
  apellido del primero, con sus partículas ("De la Fuente"). Elegir llena
  **CRS** (el del primero; la etiqueta dice "(+N)" cuando la party trae más de
  uno: en PGO cada acompañante tiene su CRS), **Party** y **Fecha** (DD-MM de
  la llegada). También pone la pestaña de idioma de cada plantilla con la regla
  de `notas_checkout.py`: español a los hispanohablantes, portugués a Brasil y
  Portugal, inglés al resto, según la nacionalidad del primero.
- **El Nombre queda vacío a propósito** (owner, 2026-11-27): en el correo a la
  agencia es el contacto ("Camila"), que PGO no tiene, y un nombre de viajero
  ahí sería un error. Queda `[NOMBRE]` resaltado hasta que se escribe.
- **"✎ Editar a mano"** pasa la caja (asunto y texto de esa versión) a
  `contentEditable="plaintext-only"` (`true` donde no existe), ya rellenada.
  Lo escrito vive en memoria por grupo e idioma (`RC_PL_MANO`): desde ahí los
  campos no lo cambian, "Copiar" copia lo escrito y "Volver a la plantilla" lo
  descarta. La línea de aviso aparece al entrar en edición, no al primer
  tecleo: nada se mueve mientras se escribe. **Elegir otra llegada descarta
  todo lo escrito a mano**: es otro correo, y el texto de la reserva anterior
  no se puede colar.
- **El dato crudo y lo que no calza**, como la línea "Opera: …" de Notas de
  check-out: bajo los campos (no entre el selector y ellos, así elegir no los
  corre; medido Δy = 0) va en gris lo que trae PGO por persona (nombre, CRS,
  hab, nacionalidad, IN/OUT, grupo) y en ámbar los avisos: varios CRS, sin CRS,
  sin grupo (party sacada del apellido) y nacionalidades de idiomas distintos.
- **Datos que llegan con la vista abierta**: `viajerosFetch` llama a
  `rcPlLlegadasRefrescar()`, que cambia sólo las opciones y nunca con el
  selector en uso. Sin sesión o sin doc, el selector dice que no hay llegadas y
  los campos se escriben a mano como antes.

**Pendiente del generador (fuera del repo):** `inline_html` usa
`\*\*([^*]+)\*\*` para la negrita, que falla cuando la negrita lleva una cursiva
adentro: 21 pasos de *PM y extensión* y *Night Audit* salen con `**` literales (y
en uno pone la negrita donde no va). Arreglo de una línea, verificado sobre una
copia (corrige esos 21 campos, no cambia ningún otro):
`re.sub(r"\*\*((?:[^*]|\*[^*]+\*)+?)\*\*", r"<strong>\1</strong>", t)`.

### 3.7 La carta editable (módulo `med`, 2026-10-10)

**Qué resuelve.** Hasta acá cambiar un nombre, un guion o una ✓ de la matriz era
un commit. Ahora el equipo lo corrige desde la ficha: **manteniendo presionada**
(~½ s) cualquier ficha de plato (almuerzo, cena, bar, búsqueda), de vino o de
trago aparece una burbuja **✎ Editar** sobre el dedo; en escritorio, con clic
derecho. Sin botón a la vista, a pedido del owner: la ficha se ve igual que
antes. Sin PIN propio: quien pasó el gate (§4.4) edita.

La presión larga vive en listeners delegados sobre `document` que buscan
`[data-med-id]` (`data-med-col` dice qué editor abrir), así que cualquier ficha
nueva se vuelve editable sumando esos dos atributos. Moverse más de 10 px es
scroll y cancela; el click que el sistema dispara al soltar se traga, para que
la ficha no se abra o cierre por debajo; esas fichas llevan
`-webkit-touch-callout:none` y `user-select:none`, así iOS no ofrece copiar ni
abre la lupa. Es
decisión del owner, y explícita: el material del asesor trae errores, así que la
matriz ✓/✗ también se edita, sin fricción.

**Qué se edita.**

| Dónde | Campos |
|---|---|
| Plato (ES/EN/PT) | nombre, nombre corto, guion breve y extendido (o la descripción de los platos antiguos), nota de cada `✓*`, "por qué" de cada maridaje |
| Plato (sin idioma) | matriz de 9 ejes (`✓ · ✓* · ✗ · ?`), vinos del maridaje, foto, alérgenos en prosa (platos sin matriz), día y posición |
| Rótulos (ES/EN/PT) | nombre de la bandeja/familia y título de la sección, desde la ficha de cualquier plato que los use. Valen para todos los días |
| Vino | identidad, terroir, viña, estilo, frase corta, desarrollo (por idioma) · nombre, valle, tipo |
| Trago | método, vaso, hielo, garnish (por idioma) · nombre, ingredientes |

**El original vive en el código; Firebase guarda sólo lo editado.** Es la misma
idea que el overlay de traducciones (§5) llevada a la base:

```
menu_ediciones/
├── campos/{col}/{id}/{lang}/{campo…} = valor     col: platos · vinos · tragos · rotulos
│                                                  lang: es · en · pt · x (sin idioma)
├── fotos/{id}  = data URL JPEG (~60-120 KB)       se pide recién al abrir esa ficha
└── meta/updatedAt
```

Se eligió así, y no copiar los ~140 platos a la base, por tres razones: si la
base no contesta el menú se sigue viendo entero; no hubo que escribir de una
vez el catálogo en la base de producción; y **"Restaurar original" es un
DELETE** (campo por campo con `↺ original`, o el ítem entero con dos toques).
Un campo que vuelve a su valor original se borra de la base, no se guarda dos
veces.

**Se aplica mutando los objetos de siempre.** `medAplicar()` restaura primero la
foto del original (`MED_SEED`, tomada una vez al arrancar) y encima aplica las
ediciones sobre `DISHES`, `BAR_DISHES`, `DISH_TRANS`, `WINES`, `WINE_TRANS`,
los tragos y `UI`. Por eso el buscador (en los tres idiomas), el Comande, los
hermanos 💡, Estudio y los maridajes ven lo editado sin saber que el módulo
existe. Los platos 2026 copian el guion breve en `desc` (`menuToDish`): si se
edita el guion, la copia lo sigue.

**Ciclo de vida.** Al arrancar se aplica la copia local (`ata.menued.v1`) y se
pide `/menu_ediciones/campos`; se vuelve a pedir en cada revalidación al
despertar (`pwaRevalidar`). Guardar es **optimista**: se aplica y se cierra al
instante, y si la base rechaza se deshace en pantalla con aviso. Un solo PATCH
multi-ruta por guardado — la foto nueva viaja en el mismo PATCH que su marca
(`photo: 'fb:{ts}'`), así nunca queda una marca apuntando a una foto que no llegó.
Dos personas editando el mismo plato pisan campo por campo: gana el último
guardado de ese campo, no el del plato entero.

**Valores especiales**, porque Firebase borra los nulos y los arrays vacíos:
`'-'` en `diet.{eje}` = sin dato (la regla de oro de §3.1 sigue: sin dato nunca
se pinta apto) · `'-'` en `photo` = sin foto · `''` en `wines`/`ingredients` =
lista vacía.

**Día y posición.** En las bandejas fijas (buffet, principales y postres de
almuerzo) la posición es la bandeja: si está ocupada, **los dos platos se
intercambian**. En las listas (cena, sopa, bar, postres antiguos) se inserta y
se renumera `orden` de toda la lista; sin edición el orden es el del array
(`menuOrden`). Si por cualquier camino dos platos quedaran en la misma bandeja,
se dibujan los dos (`menuSlotTiles`): un plato nunca desaparece de la vista.
Restaurar un plato movido devuelve también a su lugar al que había ocupado su
bandeja.

**Texto, nunca marcado.** Vinos, tragos, rótulos, descripciones antiguas y el
"por qué" se pintan como HTML crudo en sus renders; lo editado pasa por
`medEsc` (escapado + saltos de línea). Lo demás ya pasaba por `vjEsc`.

**Los tragos no traían id**: `medId` se deriva del nombre ORIGINAL al arrancar
(`c-`/`m-`/`mo-` + slug), así renombrar un trago no le cambia la identidad.

**Pendiente del owner, una vez:** la regla de `menu_ediciones` en la consola
(§4.3). Sin ella la app lee y muestra el original igual, y al guardar dice "No
se guardó…" y deshace.

**Lo que NO cubre todavía:** agregar o borrar platos (se editan los que existen),
los guiones de "Maridajes generales" y los tips de vino. Estudio cruza índice ↔
Menú por posición **y nombre**: renombrar un plato a algo muy distinto hace que
ese cruce falle cerrado (sin matriz prestada), que es el comportamiento seguro.

### 3.8 Experto: los estándares de comedor, para estudiar y practicar (2026-11)

**Qué es.** La pauta con la que se evalúa al equipo —"Pautas de observación
GEO", un Excel con una hoja por servicio— convertida en material de estudio. El
molde es la pauta de cena que el owner armó en su Cockpit: el servicio de un GEO
partido en **fases**, cada una con su **ancla** (el momento que la dispara: "te
paras frente a la mesa") y una **frase para memorizar** ("Me presento ·
restricciones · pregunto · propongo · peques"). Ocupa el lugar de Checklist en la
tira.

```
[ buscar estándar, tiempo o palabra ]
 DESAYUNO │ ALMUERZO │ CENA │ EQUIPO     ← preselección por hora, no muro
[ MODO ESTUDIO ] [ MODO SERVICIO ]
0. Arribo  1. Presentación  2. Líquidos …  ← mapa: toca y salta a la fase
┌ (0) Arribo  QUIEN RECIBE ─────────────┐
│ ANCLA: EL VIAJERO CRUZA LA PUERTA     │
│ Saludo en 30 s · sonrío · elige · …   │
│ ☐ ⏱ máx 30 s  El viajero fue saludado │  ← tapado (blur) en Estudio
│ …              [ Revelar puntos ]     │
│ ┃ TIP · Antes de que llegue el GEO    │  ← tips sólo en Estudio
└───────────────────────────────────────┘
```

**Dónde va cada cosa de la pauta.**

| Pauta (por hoja) | En Experto |
|---|---|
| I · Arribo | Fase 0 de cada servicio, rotulada "quien recibe" (lo hace GEM/GES/GEO): se estudia en el orden en que ocurre |
| II · Servicio desayuno / almuerzo / cena | Fases 1..n del servicio (21 · 36 · 35 puntos), en el orden de la pauta |
| III · Colaboradores | Equipo › Presencia y actitud |
| IV · Producto | Equipo › Salón y mesas |
| IV · Buffet (sólo desayuno) | Equipo › Buffet de desayuno |

Lo que la pauta repite en las tres hojas (Colaboradores, Producto) va **una
vez**; cada punto lleva `src` con las filas de origen (`d4 a4 c4`) y, si no
aplica a los tres servicios, una etiqueta con los que sí ("almuerzo · cena").

**Transcribir, no reescribir.** Mismo orden y mismo contenido que la pauta. Sólo
se pasa a afirmación, se corrigen tildes y el tiempo límite sale a una etiqueta
`⏱` ("máx 3 min sentados"); "si aplica" va a la suya. **El cruce se hace a
máquina** (scratchpad, no repo): se extraen los puntos del Excel con openpyxl, se
evalúa `EXP_SEGS` con node y se exige el mismo conteo por sección y que cada fila
de Colaboradores/Producto/Buffet esté referenciada por **exactamente un** `src`.
Debe dar 0. Los pares de baja similitud se leen a ojo: son los que pasaron el
tiempo a la etiqueta.

**Dos modos.** *Estudio*: los puntos de cada fase van tapados (blur) hasta
"Revelar"; con el ancla y la frase se repasa de memoria y se comprueba. Volver a
Estudio los vuelve a tapar. Los tips viven sólo acá. *Servicio*: los puntos se
marcan con el pulgar; contador por fase, barra del servicio, y la fase completa
se pinta teal. Marcar **parcha en sitio** (clase + contadores), sin `innerHTML`:
medido Δy = 0 del punto tocado.

**Marcas personales, nunca Firebase.** `localStorage` (`ata.experto.v1`), por
aparato y por segmento. Vencen a las **12 h** (un servicio): al día siguiente se
arranca limpio sin tocar nada. Es una herramienta de práctica, no un registro de
cumplimiento —eso era el Checklist—, así que no hay nada que sincronizar.

**Tips: datos vivos, y fallan cerrado.** Los vinos salen de `WINES` (los
incluidos = todo lo que no es `premium`), los guiones de `GUIONES`, los platos
del día de `DISHES` con `menuTodayCycleDay()`, y "frutos secos y penicilina en la
cena" de los alérgenos de cada ficha. Cada píldora salta a su ficha en Vinos o
Menú. Un tip que cita platos por id (`platos:[…]`) **no se muestra** si alguno ya
no está en la carta; uno "de hoy" sin platos tampoco. Al portar los tips del
Cockpit se corrigieron tres contra la carta real: la lista de frutos secos dejaba
afuera el Carrot cake, la milhoja no es "el único postre sin gluten" sino el
único que su ficha **declara** sin gluten, y el filete ya no está en la cena.
Los tips de desayuno y almuerzo los redactó el asistente desde la data del
Handbook y se rotulan **"· borrador"** en pantalla hasta que el owner los revise
(quitar `borrador:true`).

**Buscador transversal.** Igual que Checklist y Recepción: estático fuera de
`#exp-root`, acento-insensible, AND de términos (los de una letra se ignoran: la
"s" de "30 s" calzaba con todo). Busca puntos y tips de los cuatro segmentos,
con el segmento activo primero. Tocar un resultado salta al segmento y la fase,
la revela, y si es un tip pasa a Estudio. El scroll va **un tick después** del
repintado (como `chkScrollToTask`): con el `innerHTML` recién cambiado el scroll
suave se cancela.

**Idioma: sólo ES**, como todo lo operativo. La ops-strip se colapsa como en
Recepción (`body.in-experto`), con la misma compensación de scroll.

---

### 3.9 ATA Tools: la marca y el panel Hoy (2026-11)

**El cambio de nombre.** "The ATA Handbook" describía lo que la app fue al
principio: un manual. Hoy la mayor parte de su valor está en herramientas
(Comande, Café, Experto, Quincho, Estudio, el importador de rostros) y en el
dato diario que PGO sincroniza, y el owner notó que eso se usaba poco: la
identidad de "manual" ponía la consulta al frente y las herramientas al
fondo. La marca pasa a **ATA Tools** y la parte de arriba de la pantalla se
reordena para que lo diario y lo accionable se lea primero.

**La marca.** Dos voces que la app ya tenía, sin fuente ni color nuevos: ATA
en la Cormorant itálica sienna (el oficio, el lugar) y TOOLS en la Courier
Prime de los contadores y las tabs (el instrumento). **Las dos O son
engranajes** (idea del owner): un `<symbol>` en el sprite del comienzo del
`<body>` (`#ata-gear`, y `#ata-gear-b` girado medio diente). Puntas a 42,
raíz a 35, hueco de 27, 8 dientes; los centros a **78** de 100 unidades. Ese
número no es estético: entre 77 y 84 la punta de uno no toca la raíz del otro
y los dientes se cruzan. Se verificó a máquina (0 choques en todo el giro); la
primera versión, con centros a 80 y puntas a 46, chocaba.

| Dónde | Cómo gira | Por qué |
|---|---|---|
| Header | 40 s la vuelta | Se nota por el rabillo del ojo, como el halo del cumpleaños. |
| Header, mientras sincroniza PGO | ×14 (`marcaGiro`) | La marca trabaja cuando la app trabaja: `viajerosFetch` y el ↻ del panel la aceleran. |
| Telón de intro | arranque (0 → ~370°/s → crucero) y 7 s; al salir frena por inercia | El telón está arriba mientras la app carga. Ver "El telón" abajo. |
| Gate | 40 s; 3 s verificando la clave | Esperar el PIN no es trabajo; verificarlo sí. |
| `prefers-reduced-motion` | quietos | — |

`marcaGiro` cambia **`playbackRate` por asignación directa**: conserva
`currentTime`, así no hay salto de fase y nunca se desengranan.
`updatePlaybackRate()` quedaba "pending" en las animaciones de SVG y no se
aplicaba (medido en Chrome headless: 1000 ms de animación por segundo antes y
después). Cambiar `animation-duration`, en cambio, recalcula la fase y el
engranaje salta. Es un contador y no un booleano: el ↻ y una revalidación
pueden solaparse.

La marca vive escrita en el HTML (header y telón: pinta sin JS) y en
`marcaHtml()` para el gate. `setLang` ya no reescribe el título (un
`innerHTML` reiniciaría la animación). El subtítulo "Detail, at hand." quedó
sólo en el telón. **`GATE_EMAIL` y `GATE_SALT` siguen diciendo `ata-handbook`
a propósito**: son la cuenta de Firebase y la sal del PBKDF2; renombrarlos
cambia la contraseña derivada del PIN y deja a todos afuera. El bucket del SW
también conserva el prefijo (`ata-handbook-v4`).

**El panel Hoy.** Lo que antes era una línea mono bajo el título (el banner
PGO) pasa a ser el primer bloque: `section.hoy` envuelve la cabecera
(`#hoy-dia`: fecha + servicio, con un punto si está en curso; `#hoy-sync`:
frescura del sync de PGO con el mismo punto teal/gold/coral de la tab, que es
también el botón ↻), las tres celdas (`#pgo-banner`, mismo lenguaje que "En el
lodge" de la tab PGO), el rush y el cumpleaños, y al pie la `ops-strip` de
siempre (clima). Las celdas siguen siendo puertas: abren PGO ya filtrado
(`pgoBannerOpen`). El ↻ dejó de tomar un renglón propio.

**Alto reservado** (§6, "nada se mueve bajo el dedo"): las tres celdas existen
en todos los estados —cargando `·`, sin datos `—`, con cifras— con alto fijo de
52 px (eran 62: en el iPhone real, con la barra de Safari, el primer plato
quedaba al pie — QA del 2026-11-10), y el estado vive en el botón de la cabecera. Medido: el Y de
`.main-tabs` es idéntico cargando, sin datos, actualizando, con falla y
cargado. Cumpleaños y rush siguen siendo renglones que aparecen con el dato,
como antes. La cabecera se repinta sola cada minuto (`hoyHeadRender`) sin
tocar las celdas. En Experto, Recepción y Checklist se esconde el pie (el
clima ya se escondía; sin él quedaba la regla sola).

**Íconos en la tira.** Monolínea, en `currentColor` (gris en reposo, ámbar en
la activa), arriba del rótulo y no al lado: así el ancho de cada tab sigue
siendo el de su palabra y las seis entran en una fila a 375 px (323 de 343,
medido también en EN y PT). Viven en el mismo sprite (`#i-menu`, `#i-vino`,
`#i-pgo`, …). El rótulo va en `.tab-l` y `setLang` lo cambia con
`tabSetLabel`: un `textContent` sobre el botón se llevaría el ícono.

**El telón (2026-11).** El momento de apertura se aprovecha una vez por día
operativo (corte 04:00, `ata.telon.dia` en localStorage); las demás aperturas
del día ven el telón de siempre (`.corto`). Lo decide un `<script>` inline
pegado al markup del telón, antes del primer pintado, porque la coreografía es
CSS y arranca sola: el script grande llega cientos de ms después y no puede
mandar sobre ella. `ATA_TELON_T0` es el cero, y MIN/MAX se cuentan desde ahí.

| t (desde el pintado) | Qué pasa |
|---|---|
| 0,05 s | Aparece el par de engranajes, quieto, desde escala 0,5. |
| 0,2 – 1,45 s | Arrancan: `telonArranqueH/A`, 40 tramos de un perfil de velocidad suave (pico ~370°/s, se asienta en el crucero de 7 s). |
| 0,48 s | La T y las LS salen de detrás de los engranajes (van debajo: `z-index` de los engranajes). |
| 0,66 s | ATA se entinta de izquierda a derecha: `mask-image` con borde blando que se corre. |
| 1 s | La regla dorada se tira desde el eje del par (`transform-origin` 68 %, medido). |
| 1,15 s | La frase. Mínimo para levantar: 1,65 s (corto y movimiento reducido: 0,9 s). |

El arranque suma **270°, múltiplo de 45°** (el paso de 8 dientes): el crucero
entra desde 0° y el engranaje se ve idéntico, sin salto. Todo es transform,
opacity o máscara: corre en el compositor mientras el hilo principal está
ocupado con el boot.

**La salida** (`telonVuelo`): la marca del telón vuela y se achica hasta la del
header (mismo markup, 44 → 30 px), el fondo —que vive en `::before` justamente
para esto— se disuelve y la app aparece detrás. Los engranajes frenan por
inercia desde el crucero hasta la velocidad del header (reposo, o ×14 si PGO
sincroniza): una bezier cuya pendiente inicial es la de una velocidad y la final
la de la otra. Al aterrizar el header toma el ángulo exacto (`currentTime`) y se
cruza en 200 ms con la que voló: la capa escalada se rasteriza más delgada que
el texto nítido, y el cambio seco se veía como un "pop" de grosor. Sin Web
Animations, con movimiento reducido o con el header fuera de vista, el telón
se levanta como antes. El aviso de la cena sigue igual: espera el toque y
después vuela.

**Lo que no se tocó:** el orden de las tabs y la tab por defecto (Menú). El
protagonismo de PGO lo da el panel, que está arriba en todas las tabs; mover
la tira habría costado la memoria muscular del equipo. Una barra inferior fija
quedó evaluada y diferida: choca con la bandeja del Comande, el editor de la
carta y los visores.

**Capa navideña (2026-12).** Una capa de temporada que se enciende y apaga
sola por fecha (1 dic → 6 ene, día operativo con corte a las 04:00). El script
inline de al lado del telón pone `html.navidad` y `window.ATA_NAVIDAD`; con
`?navidad=1` o `?navidad=0` se fuerza para QA. Todo es CSS bajo `html.navidad`,
salvo la nieve, el trineo y el saludo, que ese mismo script agrega al telón y
al `<body>` sólo en temporada. Fuera de temporada el DOM queda igual que antes.
- **Estrella**: `::after` de `.marca-oo`, donde engranan las O. Como es de la
  marca, sale en el header, el telón y el gate, y viaja en `telonVuelo`.
- **Telón completo**: un trineo baja en curva, recorre la regla dibujándola y
  a su paso dispara las animaciones de siempre con otros tiempos (ATA se
  entinta, sale la T, arrancan los engranajes, salen las LS). Sube, suelta la
  estrella y sale "Felices fiestas". La regla nace del ancho de la marca y se
  asienta en sus 96 px. El trineo vive dentro de `.marca` y su avance es un
  `translateX` en % del ancho de la marca, así que sigue a la marca aunque
  cambien las métricas de la fuente. `MIN_MS` sube a 2,05 s, sólo en la
  primera apertura del día. En el telón corto sólo aparece la estrella; con
  movimiento reducido no hay nieve ni trineo.
- **Nieve** (telón y franja del header, se funde antes del panel Hoy) y
  **guirnalda** colgando del borde del panel Hoy. La guirnalda es un SVG con
  SMIL de fondo en `.hoy::before`, que sobrevive a los repintados del panel
  sin tocar su markup. Todo es absoluto con `pointer-events:none`, así que la
  capa no mueve ni tapa controles. Sin color ni fuente nuevos.
- El diseño (canvas con el telón en bucle, el landing y la coreografía) se
  hizo antes de implementar. El saludo va sólo en español: el idioma no se
  persiste y el telón pinta antes de que exista `t()`.

---

### 3.10 Menús imprimibles (`menus.html`, 2026-11)

La segunda página del repo. Arma los menús impresos de la mesa (almuerzo,
cena y postres en 4 días; bar, tragos, vinos incluidos y premium fijos; desayuno; masajes del spa) y los exporta a **PDF carta
horizontal con el mismo menú dos veces por cara**, igual que los originales de
`FORMATO MENÚS`. Se abre desde la vista Menú (enlace discreto "Imprimir menús ↗"
bajo Almuerzo/Cena/Bar, oculto en Estudio). Va en la misma ventana a propósito,
porque en la PWA de iOS una pestaña nueva abre Safari, y Safari no comparte el
`localStorage` del gate.

**Por qué es otra página y no un módulo de `index.html`:** sólo la usa quien
imprime, una o dos veces al día y desde el PC. Cuesta ~73 KB de HTML y ~108 KB
de fuentes que la app no tiene por qué cargar en cada boot del iPhone. Sigue
las reglas de la app: vanilla, sin build y con un único archivo.

**El catálogo es el de la app** (auditoría del 2026-11-11, revierte la decisión
del 2026-11-10). La primera versión transcribía los PDF de diseño, y la cena de
esos PDF era una carta anterior: ninguno de sus platos estaba en la app. El
almuerzo traía arroz donde la base dice quinoa, salsa tonkatsu donde dice chañar,
"Limón, miel y quinua" en vez de Pomelo y los membrillos en el día equivocado.
Ahora `BASE` de **cena, postres de cena, almuerzo y postres de almuerzo** sale a
máquina de `DISHES` + `DISH_TRANS` (script en el scratchpad, no en el repo):
nombre en oración (mayúscula sólo al comienzo, salvo Flat Iron / Mont Blanc), el
inglés de la ficha y el orden de la carta impresa vigente (fotos del owner):
cena = ENTRADAS / ENTRÉE (ensalada, carne, vegano, dip, mar) + PLATO PRINCIPAL /
MAIN COURSE (mar, res, ave/cerdo, vegana), sin canasta ni el pie "*Disponible
menú de bar" (con 5 + 4 no cabía y la carta vigente no lo trae); postres de cena
en su propia hoja (POSTRE / DESSERT, sólo los 3, sin helado ni fruta); almuerzo
en el orden del PDF (res, mar, ave/cerdo, vegana) y sus postres con el helado y
la fruta del impreso. Bar y desayuno siguen siendo los del diseño.

**Los íconos son la matriz de la app, por ingrediente** (owner: "los íconos de la
app mandan", pero "la contaminación cruzada no va, sino todo estaría
contaminado"). ✗ o ✓* en el eje → ícono "contiene" **si la ficha nombra el
ingrediente** (nombre, guion breve/extendido o nota): `mar` ← Mar, `lac` ← Lac,
`nue` ← FS, `glu` ← **GS** (gluten como ingrediente; GE, el de celíacos, marca
también trazas y ponía gluten en casi todo), vegano si Veg = ✓, vegetariano si
Vgt = ✓. Un ✗ sin ingrediente a la vista se toma como contaminación y no lleva
ícono; el generador los lista. Al 2026-11-11 eran dos: Mar en el Pescado al pil
pil del almuerzo (sólo caldo de pescado) y Lac en la Milanesa de cerdo. Casi
todo lo demás sí tenía su ingrediente (la Mar de la milanesa es la salsa de
ostra). Un eje sin dato conserva el ícono del PDF (pasa sólo en el bar, de
matriz parcial).
**Cartas de vino** (2026-11-12, tipos `vinos` y `vinosPremium`, "Carta" de un
solo día). Los originales eran Word en A4: los incluidos ("ATACAMA HOUSE WINES",
lista centrada de vino / cepa, en Calibri Light) y los premium ("VINOS
ESPECIALES / WINE SELECTION", secciones Blancos / Espumantes / Tintos, vino /
*origen – cepa* / "Price: …", en Objektiv Light). Se conserva el formato de cada
una, en Objektiv sobre la media carta, con el logo de las otras hojas; sin
íconos ni leyenda. La premium calza con Objektiv Light al 0,5 pt; la de incluidos
va a 9,12 pt como los platos (nombre Regular, cepa Light). Se cruzaron a máquina
contra `WINES` y los errores del Word se corrigieron con la ficha: Tabalí,
Longaví, Clos de Luz, SOLdeSOL, Pura Fe, Rosé, Pierre Péters, "WINE SELECTION",
"D.O." completo, Seña en D.O. Valle de Aconcagua (el Word repetía el "Aconcagua
Costa" de Las Pizarras) y Rukumilla como Assemblage (una copia decía Cabernet).
Errázuriz Las Pizarras tiene ficha en la app desde el mismo día (de la ficha
técnica de la viña); Aquitania Chardonnay (Casablanca) está en la app y no en
la carta.

**Carta de tragos** (2026-11-12, tipo `tragos`, "Carta"). El original es un Word
en A4 vertical cortado al medio: dos cartas angostas y altas. Se conserva ese
formato (`alto: true`, 306 × 792 pt, media carta vertical): su hoja es una
página **vertical** con nombre (`.hoja.alta{page:vertical}` + `@page vertical`),
con las dos copias lado a lado, y en el mismo PDF conviven con las apaisadas.
Girar las dos copias dentro de la hoja apaisada no sirve, porque Chrome parte la
carta alta entre páginas al imprimir. El título va como el del menú del bar
("MENÚ BAR /BAR MENU"); las secciones en itálica, sin filete; el nombre en negrita
y los ingredientes rectos. Sin íconos. Se cruzó contra `COCKTAILS`/`MOCKTAILS`:
cinco tragos de la carta no tienen receta en la app y cuatro dicen otra cosa que
la receta (ver el commit). Se transcribió la carta y se corrigieron sólo las
erratas (owner: "aquí es mejor respetar lo que dicen los PDF").

**Carta de masajes** (2026-11-12, tipo `masajes`). Es lo único de la imprenta
que no viene de la app: vive sólo en `BASE`, para tenerla a mano y editar algo
puntual. El original ya era Objektiv en carta vertical con dos copias, así que
usa el mismo formato alto y calca sus medidas (`margen` propio de 42,6 pt).
Cada masaje es `{es, en, tarifas, des_es, des_en}`: nombre en Medium + "/ Name"
en itálica, una línea por tarifa (`tarifas` = "50 $120 · 90 $200", la lee
`tarifas()`; lo que no entienda sale tal cual) y las descripciones es / en
justificadas, como el Word. Erratas corregidas: "ntenso", "tissue,ideal", el
salto de línea dentro de Piedras Calientes, el peso de los nombres (el Word
mezclaba Light y Medium) y los $1200 del Drenaje de 90 minutos en la copia
derecha (la izquierda dice $200). El modelo de un vino es
`{es: línea 1, en: línea 2, precio}`; el buscador de una casilla ofrece platos
para platos y vinos para vinos (`catDe`).

**La carta viva** (2026-11-22, owner: "si cambio un plato de día en ATA Tools,
quiero que se vea en la imprenta"). Cena, postres de cena, almuerzo y postres de
almuerzo ya no salen de una foto: `cargarCatalogo()` pide el propio `index.html`,
saca con `literal()` los arreglos `MENU_PRINCIPALES`, `MENU_POSTRES`,
`MENU_CENA_MINI/PRINCIPALES/POSTRES` y el `en` de `DISH_TRANS` (cuenta corchetes
saltando strings y comentarios, y evalúa sólo ese trozo), y `derivarCarta()`
aplica encima `/menu_ediciones/campos` **en vivo**: día (`x.day`, en numeración
de la app → menú de cocina con `docDe`), bandeja, orden, nombre es/en y matriz.
Las reglas del generador del 2026-11-11 quedaron en código (`CARTA`, `frase`,
`iconosDe`, `SIN_ICONO` para las dos contaminaciones) y se cruzaron a máquina:
la carta derivada es **idéntica** a `BASE`. Se eligió leer `index.html` y no
mover el catálogo a un archivo compartido para no tocar la app del salón; si
algún día ese archivo existe, `cargarCatalogo()` es el único punto a cambiar.
`BASE` queda como **foto de respaldo** (con el `id` de cada plato): es lo que se
ve si `index.html` o la base no contestan. Un plato nuevo en el código entra solo
a la imprenta; uno con bandeja nueva necesita su lugar en `CARTA`. Caveat: un ✗
nuevo puesto desde la app pinta ícono aunque sea contaminación; se corrige desde
la casilla (y queda guardado).

**Slots y buscador.** Cada día de cada tipo es una lista de casillas. Una
casilla abre su editor, donde el buscador "Cambiar por…" busca en *todo* el
catálogo (cualquier tipo y día, sin acentos) y reemplaza con un Enter. Ahí
también están los 6 toggles de íconos, el texto libre es/en (lo que falte en
inglés sale en rojo), ↑ ↓, Quitar y ↺. El buscador global (`/`) salta niveles
directo a la casilla. La leyenda de la hoja se extiende sola si un plato trae un
ícono que el tipo no usa.

**Estado: compartido y en vivo** (2026-11-22). Se guardan sólo las diferencias
con la carta, en Firebase `/menus_imprenta`, y todos los equipos con la página
abierta las ven al instante (SDK compat de la app, `on('value')` por WebSocket;
la sesión es la del gate, compartida por origen):

```
menus_imprenta/
├── platos/{id}   = JSON {v, desde}       cómo se imprime ESE plato; lo sigue a cualquier día
├── secs/{t|d|s}  = JSON {lista, desde?}  la sección si cambió de forma (orden, quitar, agregar,
│                                         reemplazar); en bar/vinos/tragos/etc., la lista entera
├── manual/{t|d}  = HTML a mano           pie/{t} = texto del pie
└── meta/updatedAt
```

En texto JSON porque Firebase borra arreglos vacíos y nulos. **Dos reglas del
owner:** (1) el texto y los íconos de un plato de la carta van con el plato (si
cocina lo mueve de día, tu versión lo acompaña; el helado y la fruta del
almuerzo tienen id propio, `x-helado`/`x-fruta`, y valen los cuatro días), la
estructura va con el día; (2) si la carta cambia algo que tiene versión propia,
**gana la tuya** y avisa: `desde` guarda la carta sobre la que se editó, y la
casilla (o la sección) ofrece "Usar la de la carta" (borra) o "Mantener la mía"
(actualiza `desde`). "↺" es borrar, como en §3.7.

Escribir es optimista: `poner()` aplica y acumula en `PEND`, y `vaciar()` manda
un solo `update()` cada 300 ms. Lo que llega de la base pasa por `desdeFB()`
con `PEND` encima (lo propio que aún no sale no se pisa). Lo que llega redibuja
papel y pestañas siempre, y la lista de casillas sólo si nadie teclea en ella
(si no, al soltar el campo: "nada se mueve bajo el dedo"). Dos personas en el
mismo campo: gana la última. Copia local en `ata.menus.v2` (lo guardado, la
carta editada, la derivada, `PEND` y la selección de impresión, que es por
aparato) para el primer pintado y sin red. Sin sesión, o sin la regla
`menus_imprenta`, la página trabaja igual y lo dice en el estado; lo pendiente
sale cuando hay base. **Lo de antes** (`ata.menus.v1`, sólo en el aparato) se
ofrece subir una vez ("Subirlos"): una casilla con otro texto pasa a versión
propia de su plato y una sección con otra forma se guarda entera; no pisa lo que
ya esté en la base y no borra la copia vieja. Los cambios de la cena hechos
antes del desfase (`BASE_VER` 2026-11-12) se descartan, como antes. El respaldo
JSON baja `{v: 2, R}`; importar uno v2 reemplaza (en todos los equipos) y uno
v1 se suma. La carta va por **menú de cocina** y `docDe(t, d)` aplica el
desfase: D1-D4 son los días del ciclo, y el renglón gris dice "menú N de
cocina" cuando no coinciden.

**QA sin tocar producción:** `window.ATA_MENUS_FB`, si existe antes del script,
reemplaza la conexión (recibe `FB` y `{alLlegarImprenta, alLlegarMed, vaciar,
avisar}`). Con una base de mentira en `localStorage` + `BroadcastChannel` se
prueban dos pestañas en vivo y los cambios de la carta (`menu_ediciones`) sin
escribir nada real.

**Plantilla = vista previa = PDF** (patrón de las notas de check-out). `menuHtml(t,d)`
dibuja la media hoja en pt reales y la misma función alimenta la vista previa y
la impresión (`@page{size:11in 8.5in;margin:0}`, `armarHojas` pone el menú dos
veces por hoja). `TIPOS` guarda la geometría de cada tipo, calibrada contra los
originales renderizados a 2× con cobertura de tinta dentro de ±1 pt (98,6–99,8%):
líneas base, interlineado, tracking del título, reglas y centros de la leyenda.
`Flujo` posiciona por deltas de línea base porque Objektiv usa
`USE_TYPO_METRICS` (asc 810 / desc 254). `desborda()` mide fuera de pantalla y
el diálogo de impresión marca ⚠ lo que no cabe. "✎ Editar a mano" pasa la
página a `contentEditable` (saneado) con vuelta a la plantilla.
`?imprimir=cena|2,postres|2` arma las hojas al cargar (útil para Chrome
headless `--print-to-pdf`).

**Los errores del original se corrigen, no se copian** (owner, 2026-11-10).
Logo y posiciones canónicas por tipo, una sola longitud de regla, la geometría
de postres tomada de D2/D4, el logo que faltaba en almuerzo D3 y el pie y las
erratas corregidos. El desayuno salió de Word/Calibri y pasó al diseño
Objektiv. El espaciado del bar es el promedio de los saltos irregulares del
original.

**La fuente.** `assets/fuentes/objektiv-{Lt,LtIt,Rg,It,Md,Bd}.woff`, un
subset Latin-1 + puntuación con kern/liga (~108 KB los seis) de la Objektiv Mk1
que usan los PDFs de Explora. Es la build Trial y va en el deploy por decisión
del owner: es una herramienta interna de operación.

**Gate.** Fuera de localhost, si el aparato no tiene `ata.gate.v1` vuelve a `/`.
Es el mismo filtro liviano de la app, no seguridad (el repo es público).

---

## 4. Arquitectura de datos en Firebase

Cinco paths bajo el mismo proyecto Firebase. Cada uno con su propio
ciclo de vida y patrón de retención:

```
explora-cafe-orders-default-rtdb.firebaseio.com/
│
├── staffing/                      ← roster mensual del salón
│   └── {YYYY-MM}/
│       └── {dia} → { viajeros, geo_senior_am, geo_senior_pm,
│                     geos_am, geos_pm, apoyo_am, apoyo_pm }
│
├── desserts/                      ← postres rotativos por servicio (LATENTE 2026-06-22)
│   └── {YYYY-MM-DD} → { helado, sorbet, fruta[], ninos, enteredAt }
│       (auto-purge >4h · ya no se escribe/lee desde la UI: el módulo y su
│        strip se retiraron al poner los tips de vino; código intacto, igual
│        que /eightysix, reactivable según comentarios "LATENTE Postres/86")
│
├── viajeros/                      ← dietas y restricciones por habitación
│   └── current → { date, updatedAt, source,
│                   habs: { "01": [ { id, nombre, edad, nac, grupo,
│                                     in, out, tags[], obs,
│                                     rde? { h, n }, rdeM?, outAtM? } ] },  ← rush desayuno
│                    manana? "YYYY-MM-DD" }                ← día de rdeM/outAtM
│       (un solo doc sobrescrito por cada sync; lo escribe
│        scripts/sync_viajeros.py --from-pgo, automático cada día 10:00 UTC
│        (06:00 en Chile) vía .github/workflows/sync-viajeros.yml. El seed
│        manual (SEED_ROWS) y --from-excel quedan como respaldo. Read-only en
│        la app, sin PIN. Tags canónicos alergia-*/dieta-*/cond-* compartidos
│        script ↔ VJ_TAGS — ver §4.1)
│
├── viajeros_fotos/                ← índice de las fotos por viajero (§4.6)
│   └── {pid} → { path, ts, out, outAt?, hab, autor?, w, h, _visto? }
│       (los BYTES van a Storage viajeros_fotos/{pid}/{ts}.jpg, nunca acá.
│        La app escribe al subir/borrar; el sync purga el día del OUT tras la
│        salida, a las 24 h si el viajero desaparece antes, y las huérfanas)
│
├── orders/                        ← cola viva del café (mesero → barista)
│   └── {auto-id} → { items[], table, timestamp, status:'pending', lang }
│
├── orders_history/                ← historial de café completado
│   └── {YYYY-MM-DD}/
│       └── {auto-id} → { …, completedAt, prepMs }
│       (auto-purge >30 días)
│
├── comandas/                      ← E-Check: comandas por mesa
│   └── {YYYY-MM-DD}/
│       └── {auto-id} → { mesa, diners, openedAt, closedAt,
│                         timerStartedAt, items[] }
│       (auto-close >12h sin actividad, auto-purge >30 días)
│
├── menu_ediciones/                ← carta editable por el equipo (§3.7)
│   ├── campos/{col}/{id}/{lang}/{campo…}  (sólo lo editado; el original está en el JS)
│   ├── fotos/{id} → data URL     (se pide al abrir la ficha)
│   └── meta/updatedAt
│
├── menus_imprenta/                ← lo guardado de la imprenta de menús (§3.10)
│   ├── platos/{id}, secs/{t|d|s}   (JSON en texto: sólo lo distinto de la carta)
│   ├── manual/{t|d}, pie/{t}
│   └── meta/updatedAt
│
└── quincho/                       ← mesas del quincho (piloto, §3.5)
    └── current → { fecha, updatedAt, fuente,
                    mesas: { n: { n, pos, puestos, fisicas, grupo, titulo, nota } },
                    asig:  { pid: { m, hab, nombre, grupo, mov? } } }
        (lo escribe scripts/quincho.py `publicar`; la app sólo PATCHea
         asig/{pid}/m al mover. Un doc por evento; la app lo borra a los
         2 días de la fecha. Regla: la misma condición que viajeros_notas)
```

**Reglas de Firebase.** Cerradas desde el 2026-08-17: los 15 paths (13 + `menu_ediciones` desde el 2026-10-10 + `viajeros_fotos` desde el 2026-11-03, §4.6) exigen
`auth != null` para leer y escribir. Ver §4.3.

**Auto-purga.** Todo módulo que escribe datos temporales tiene su propia
auto-purga client-side: cuando un cliente entra a la vista, revisa
qué buckets/entradas están fuera de la ventana de retención y los borra.
Eventually consistent, no necesita Cloud Functions ni cron. El barista
de cualquier turno mantiene la base limpia por el simple hecho de
abrir la app.

### 4.1 Sync de viajeros desde PGO (automático desde 2026-07-30)

`/viajeros/current` ya no se llena a mano. `scripts/sync_viajeros.py
--from-pgo` entra al portal PGO con Playwright + Chromium headless, lee el
**Reporte Geos** (roster completo: hab, nombre, nac, edad, grupo, IN/OUT) y
**Dietas** (observaciones), los cruza por nombre normalizado y escribe el doc.
Corre solo cada día a las **10:00 UTC** (06:00 en Chile, antes del desayuno)
y también a mano desde Actions con `date` / `dry_run`.

**Secrets** (Settings → Secrets → Actions): `PGO_BASE_URL`, `PGO_USER` (es el
**RUT**, no un nombre de usuario), `PGO_PASS`, `FIREBASE_KEY`.

**Las trampas de PGO — cada una costó una corrida, no re-descubrirlas:**

| Síntoma | Causa real |
|---|---|
| `ERR_NAME_NOT_RESOLVED` | El apex `pgo-explora.com` no tiene DNS; sólo existe `www.`. El navegador oculta el "www." al mostrarlo. El script hace fallback automático. |
| Login falla con credenciales correctas | El campo de RUT está **enmascarado**: `fill()` setea el valor de una sola vez y el componente lo descarta. Hay que tipear tecla por tecla (`type(delay=45)`). |
| La grilla dibuja el encabezado pero sin filas | PGO abre en **Torres del Paine**. Sin cambiar el destino a Atacama, todo reporte sale vacío. |
| No se encuentra el menú de destinos | Está oculto hasta abrirlo, y **`innerText` devuelve `''` para elementos sin layout**. Todo el matcheo de menús cerrados va por `textContent`. |
| El menú "no existe" justo después del login | La SPA monta la cabecera unos segundos tarde. Se navega primero al reporte y se reintenta hasta 20s. |
| La fecha se escribe en el buscador | PGO es **Element UI (Vue)**. El campo de fecha se ubica por su *valor* (regex `DD-MM-YYYY`), no por clase ni por `input[type=text]`. |
| El calendario se lee como tabla de datos | Element UI usa `<table>` para el date-picker. El extractor puntúa por encabezados esperados y excluye clases `date-table|picker|calendar`. |
| El encabezado aparece sin filas | Element UI parte la grilla en **dos tablas** (header y body); se unen por cantidad de columnas. |
| Un secret vacío pisa el valor por defecto | `os.environ.get(k, default)` devuelve `""` si la variable existe vacía — GitHub siempre la inyecta. Usar `os.environ.get(k) or default`. |
| El botón "Run workflow" no aparece en Actions | `workflow_dispatch` sólo se muestra cuando el archivo está en la rama **default** (`main`). Por eso estos workflows se iteran en `main`. |

**Dos comportamientos del negocio, no bugs:** PGO abre por defecto en el **día
siguiente** (por eso el cron pasa `--date` con la fecha de hoy), y el reporte
de **Dietas lista el movimiento del día**, no a todos los in-house — el
`comentario geos` quedó cableado como segunda fuente (sólo se usa si normaliza
a una dieta conocida, para no ensuciar el campo visible), pero al 2026-07-30
venía vacío. **Pendiente de QA:** contrastar a mano si faltan dietas de
huéspedes que llegaron días antes.

**Rush del desayuno (2026-10-28).** El sync también lee el **RDE** (`/RDE`,
Reporte diario de exploración). De ahí saca la hora de salida de la exploración
AM de cada viajero y la guarda como `rde: { h:'08:00', n:'OL Quebradas' }`. Es
el único reporte que da la hora **por viajero**: la columna `exp` del Geos trae
el turno, no la hora. El RDE trae sólo el primer nombre, así que el cruce es por
habitación + comienzo del nombre (`rde_de`). Las filas que no cruzan se avisan en
el log. La app (`pgoRushCounts`) cuenta, durante el desayuno, cuántos tienen que
estar fuera del hotel en 6:30–7:30, 7:30–8:30 y 8:30–9:30. La salida de cada
viajero es la más temprana entre el RDE y el checkout de hoy (`outAt`), contando
**por persona**: el de travesía que sale a las 06:30 por las dos vías cuenta una
sola vez. La salida justo en el borde va al rango **anterior** (decisión del
owner: desayunan antes de irse). "HOTEL AM" se cuenta aparte. Sin `rde` en el
doc no se dibuja nada: un 0 · 0 · 0 se leería como una mañana tranquila.

**Rush de la noche anterior (2026-10-29).** El rush se ve desde las **22:00 del
día anterior** hasta el fin del desayuno, con su fecha ("RUSH 29/10"). A esa
hora el doc todavía es de hoy, así que las corridas habituales de tarde-noche
(hora de Chile ≥ 18, `RDE_MANANA_DESDE`) leen además el RDE de **mañana** y el
`reportInOut` de mañana. Eso queda en `rdeM` / `outAtM` por viajero, más
`manana: "YYYY-MM-DD"` en el doc. `pgoRushDia()` elige según el reloj del
aparato: a las 22:00 o después toca el día siguiente, y hasta las 09:30 el de
hoy. Ese día se compara con `date` (usa `rde`/`outAt`) o con `manana` (usa
`rdeM`/`outAtM`). No se agregó ninguna corrida: el rush nocturno se refresca
con las de 20 y 22 h, y desde las 6 h la corrida del día pasa a `rde`.

**El rush cuadra con el desayuno (2026-11-30).** El 30-11 el rush sumaba 28 y
el banner decía 39 desayunos. Faltaban 6 con checkout 10:00 sin exploración
(el RDE sólo trae a los que salen) y 5 llegadas temprano. Ahora
`pgoRushCounts` usa la **misma población** que el contador: presentes en la
ventana del desayuno (`vjPresenteEntre`; de noche, con `outAtM`). Cada persona
cae en un solo cajón: 6:30 (incluye a los que salen antes de las 6:30) · 7:30
· 8:30 · **+9:30** (salen después, o no salen sin ser HOTEL AM) · HOTEL AM ·
**LLEGAN** (llegan hoy sin fila RDE; de noche, `llegadas` con `inAt` ≤ 09:30,
que el sync toma del `reportInOut` de mañana). La línea es una fila de columnas
(etiqueta arriba, cifra abajo, línea fina entre columnas) en el alto del logo:
entra en una línea a 375 px. El sync además cruza por nombre las filas del RDE
sin hab ("N/A") y loguea quién desayuna sin fila RDE.

**Logo RUSH (2026-11-01).** El rótulo del renglón ya no es la palabra "rush" en
10px: es un logo SVG inline (RUSH en itálica con dos rayos, 36px de alto) en
rojo `#E5202A` sin fondo, el único color fuera de la paleta — lo eligió el owner
(chiste reconocible). La fecha sigue al lado en el gold de siempre. El texto
usa `textLength` para medir igual con Helvetica Neue (iOS) que con Arial, y la
fila pasó a `align-items:center` porque un SVG no tiene línea base.

**Para depurar sin adivinar:** el script imprime un *mapa de estructura* de la
página (tablas, encabezados, contenedores repetidos, clases) cuando no
encuentra la grilla — sólo metadatos, nunca datos de huéspedes. Los inputs
`dump_html` / `trace_net` del workflow guardan HTML y llamadas XHR; **el HTML
tiene datos personales**, por eso `retention-days: 1`.

**Próximo paso (diferido a pedido del owner):** extraer más campos del viajero
(preferencia de agua, vinos, special requests) para una ficha rica. Lo difícil
declarado no es guardarlos, sino **cómo esa información interactúa con el
resto de la app**.

### 4.2 PGO: dos vías de extracción, y cuál conviene

PGO se puede leer por **dos caminos distintos**, y hoy el sync usa los dos.
Esta sección existe para no volver a descubrirlo desde cero.

| | Frontend (HTML) | Backend (GraphQL) |
|---|---|---|
| Cómo | Playwright + Chromium navegan y leen `<table>` | Un POST a `backend.pgo-explora.com` |
| Hoy alimenta | Dietas, comedor, cumpleaños · **Geos queda de respaldo** | **roster** (`travellersInhouse`) + horas (`reportInOut`) |
| Costo | ~40-60 s: bajar Chromium, login, destino, 4 navegaciones | milisegundos, una llamada |
| Se rompe con | cualquier cambio de UI: clases, botones, date-pickers | sólo si cambia el contrato de datos |
| Descubrimiento | prueba y error contra el HTML | **introspección**: el esquema se autodocumenta |

**El backend está abierto a introspección** — 185 queries, y cada tipo se puede
interrogar. `reportInOut` devuelve `TypeTravellerIn` / `TypeTravellerOut` con
~127 campos cada uno. Atacama es **`hotelId: 2`** (Torres del Paine es el 1:
pedir el equivocado devuelve datos válidos de OTRO lodge y no se nota mirando
el resultado).

**Lo que decidió la comparación no fue la velocidad, fue la CALIDAD del dato.**
Tres hallazgos de la migración parcial, todos verificados contra datos reales:

1. **El HTML entrega datos ya cocinados.** El reporte de comedor muestra
   `IN 09:45`; la API dice que el check-in real fue **09:55**. El front redondea
   a `:15`/`:45`. Leyendo la pantalla se hereda el redondeo sin saberlo.
2. **El mojibake es del rendering, no del dato.** `PÃ©rez-Canto` aparece en el
   HTML; por la API el nombre llega correcto. Todo el trabajo de `fix_mojibake`
   existe para reparar un daño que la otra vía nunca produce.
3. **El esquema crece sumando.** `TypeTravellerIn` pasó de 126 a 127 campos en
   un día, sin romper nada. Un cambio equivalente en el HTML —una clase, un
   botón— habría dejado el sync en cero filas.

**Las trampas del GraphQL, que también las tiene:**

- **Un campo inválido tumba la respuesta ENTERA.** No degrada: devuelve `errors`
  y `data:null`. Se ve idéntico a "hoy no hay datos". Por eso `pgo_fetch_inout`
  imprime `res['errors']` — sin eso se depura a ciegas.
- **`TypeTravellerIn` y `TypeTravellerOut` NO tienen los mismos campos** pese a
  tener la misma cantidad. `arrivalTransport` existe sólo en el primero. Costó
  dos corridas descubrirlo, una por cada campo que difería.
- **La sesión sigue viniendo del navegador.** Hoy el POST viaja con las cookies
  que dejó el login de Playwright. Migrar del todo exige replicar la
  autenticación fuera del browser — el paso que falta.

#### El roster ya migró (2026-08-17)

`travellersInhouse(hotelId, date)` reemplazó al scraping del Reporte Geos.
Devuelve `ReservationType` (135 campos): la reserva aporta `room`, `checkin` y
`checkout`, y el **`traveller` anidado** (`TravellerType`, 93 campos) aporta
`firstName`, `lastName`, `age`, `nationality` y `group`.

**El criterio para migrar no fue que existiera la query, fue el cruce.** Que
los totales coincidan no alcanza: si el desglose por persona difiere, los
totales igual cuadran pero cada dieta se le asigna a otro viajero, y eso no se
nota mirando la pantalla. Se comparó nombre por nombre y campo por campo:

```
API 70 · HTML 70 · sólo API 0 · sólo HTML 0
hab 0 · nombre 0 · edad 0 · nac 0 · grupo 0 · in 0 · out 0   (difieren)
```

**El HTML NO se borró: quedó de respaldo automático.** Si la query falla o
devuelve 0 viajeros, el sync vuelve a leer la tabla en vez de caerse. Es el
corazón del módulo y de él cuelgan las dietas.

**El CRS por viajero (2026-11-04).** La misma query pide además
`confirmationNumber`, y cada ficha lleva `crs` (sólo dígitos). Es el número
que la oficina escribe en el nombre de los archivos de pasaporte, y lo usa el
importador de fotos para saber de quién es cada archivo. Se midió antes de
pedirlo (`--explore crs`, una sola corrida, valores enmascarados): 99/99
viajeros con número, **99 distintos**, y en las 41 habs compartidas cada
acompañante tiene el suyo; 7 o 9 dígitos. Ojo con `partyCode`: ése es el
compartido por la reserva del grupo, no sirve para identificar a la persona.
Cero llamadas nuevas a PGO. En el respaldo por HTML no hay CRS: las fichas
salen sin él y el importador simplemente no las encuentra.

**Las llegadas de mañana (2026-11-05).** La oficina escanea pasaportes a la
llegada y a veces el día antes, así que el rotulador (§4.7) necesita el CRS de
quien todavía no está. `--explore llegadas` (una corrida, sólo conteos) mostró:
- `travellersInhouse(hoy)` **ya trae a quienes llegan hoy**, antes del
  check-in (16/16 con CRS, nombre y hab a mediodía). Nada que agregar.
- `travellersInhouse(mañana)` filtrado por `checkin == mañana` da las llegadas
  de mañana: 23/23 con CRS y nombre; la hab puede faltar (19/23).
- `reportInOut.travellerIn` **no sirve**: va por reserva (15 CRS en 16 filas) e
  incluye las canceladas (`arrivalStatus: CANCELLED`, 7 de 16).

`pgo_fetch_llegadas` corre esa query con la fecha de mañana (**una consulta más
por corrida**) y el doc lleva `llegadas: [{pid, nombre, crs, hab, in, out, nac,
nacName?, grupo?}]` (`grupo` desde el 2026-11-27, para las plantillas de
Recepción, §3.6; ya venía en la query), **fuera de `habs`**: el corcho no los muestra en casa antes de
tiempo. El pid se arma como en `build_doc` (por nombre), así la cara subida el
día antes es de la misma ficha cuando entran al roster. `purgar_fotos` cuenta
las llegadas como presentes; sin eso, esa cara caería en "fuera del roster" y a
las 24 h se borraría como "se fue antes del OUT". Si la query falla, el sync
sigue sin llegadas.

#### Las dietas NO se migran, y esto se midió

La intuición decía que `dietReq` / `foodRestrictions` / `dietReqObs` iban a
reemplazar el parseo de texto libre. **Medido el 2026-08-17, es al revés:**

| Fuente | Casos con dato |
|---|---|
| Reporte HTML de Dietas | **9** |
| API `dietReq` | 4 |
| API `foodRestrictions` | 5 |

Los campos existen porque el sistema los soporta, no porque el equipo los
llene. Migrar ahí **perdería la mitad de las restricciones**.

⚠️ **`hasFoodReq` es una trampa:** viene `True` en 60 de 70. No significa
"tiene restricción" —sería el 86 % de los huéspedes— sino que se completó el
formulario. Apoyarse en él marcaría 60 personas con restricciones inexistentes:
el error opuesto al que se viene corrigiendo, y peor, porque *parece* dato
estructurado. Además todos esos campos traen HTML embebido (`<strong>`, `<br>`)
que habría que limpiar antes de pasarlo por `obs_to_tags`.

Lo que sí conviene algún día: sumar `dietReq` (códigos canónicos tipo `LACTFRE`)
como fuente **adicional**, en unión y nunca en reemplazo.

**Qué falta migrar**, de mayor a menor ganancia:

1. **Comedor** — se recuperarían las horas sin redondear.
2. **Cumpleaños** — el más chico, y el que hoy necesita un preparador de
   filtros propio (dos inputs de MES + botón BUSCAR, distinto de todo el resto).

El login por navegador puede quedarse: es barato comparado con navegar cuatro
reportes, y resuelve la sesión sin ingeniería inversa del token.

**La huella importa tanto como la vía.** El cron bajó de cada 30 min a cada 2 h
en franja de operación (48 → 9 corridas diarias, los 7 días). El motivo no es
técnico: cada corrida es un login a PGO con la cuenta personal del owner, y 48
accesos diarios —muchos de madrugada, desde IPs de GitHub en EE.UU.— saltan en
cualquier listado ordenado por hora. **Cambiar de API a HTML no habría movido
esa aguja**: las dos vías hacen el mismo login con la misma frecuencia, y el
HTML es más ruidoso (cuatro navegaciones contra una llamada). Lo que la mueve
es la frecuencia, el horario, y avisarle a quien administra PGO.
**2026-10-29: el owner levantó esa restricción.** El cron pasó a cada hora todo
el día (`:13`) más cada media hora entre las 18 y las 24 de Chile (`:43`). El
motivo: GitHub entregaba sólo 4-5 de las 9 corridas diarias, con atrasos de
hasta 4 h, y el rush nocturno (§4.1) necesita una corrida de tarde-noche antes
de las 22:00. La app nunca muestra datos de otro día: si la corrida no llegó,
no dibuja el rush.
La introspección (`__schema`) es la llamada más delatora —ningún frontend la
hace— y por eso vive sólo en `--explore`, nunca en el sync productivo.

**Cómo explorar sin adivinar** (`--explore`, ver la cabecera del script):

```bash
python scripts/sync_viajeros.py --explore --introspect   # queries del esquema
python scripts/sync_viajeros.py --explore inout          # probar reportInOut
python scripts/sync_viajeros.py --explore comedor        # perfilar un reporte HTML
```

Todo `--explore` es de sólo lectura: perfila columnas y formatos, enmascara los
nombres propios y **nunca escribe Firebase**.

---

### 4.3 Acceso: la puerta de atrás (reglas) y la de adelante (el gate)

**Historia en dos capas.** Primero se cerró la puerta de atrás: una sesión
anónima que el navegador obtenía solo, para que las reglas pudieran exigir
`auth != null` y la base dejara de responderle a `curl`. Eso dejaba la puerta de
adelante abierta — cualquiera con la URL de la app entraba, porque su navegador
también obtenía token. Desde 2026-09 esa segunda puerta tiene llave: **el gate
de cuatro dígitos** (§4.4). Lo que sigue describe la capa de reglas; el gate se
documenta aparte porque resuelven cosas distintas.

**Cómo funciona la capa de reglas.** Cada llamada REST lleva el token como
`?auth=<token>` y el SDK compat lo usa para sus WebSockets. Las reglas exigen
`auth != null`, así que la base responde sólo a quien lo trae. El token vence
cada hora y el SDK lo renueva solo (`onIdTokenChanged`, no
`onAuthStateChanged`).

**Qué bloquea y qué no.** Bloquea a cualquiera que tenga la URL de la base y la
consulte por fuera: un navegador, `curl`, un script. Lo que NO bloquea por sí
sola es la entrada por la app — de eso se ocupa el gate.

**El orden de despliegue no es negociable:**

1. publicar la app con auth — sigue funcionando con reglas abiertas, porque sin
   token la URL sale igual que antes;
2. recién entonces cerrar las reglas en la consola.

Al revés, la app deja de leer en pleno servicio.

**Las tres trampas, todas encontradas ANTES de cerrar y por revisar qué se
rompería:**

| Trampa | Por qué muerde |
|---|---|
| `initializeApp` duplicado | `cfInitFirebase()` creaba una **segunda** app sin la sesión. Con reglas abiertas era inofensivo; con reglas cerradas, café y comandas se quedaban sin permiso para escribir en pleno servicio. Ahora reusa `firebase.app()`. |
| Carrera del token | `fbAuthInit` corta a los 8 s para no bloquear el arranque en redes lentas. Si el token llega después, los fetch ya salieron sin auth → 401 y **pantalla vacía**, sin nada que reintente. Se resuelve reintentando desde `onIdTokenChanged`. |
| Reglas escritas de memoria | Una propuesta que no listaba `checklist_templates/_runs/_summaries/_structure`, `roster` ni `meta` habría dejado esos seis paths en la denegación por defecto: **Checklist muerto**. Las reglas se escriben SOBRE las vigentes, copiadas de la consola, nunca de memoria. |

**`menu_ediciones` (2026-10-10)** se suma a las reglas vigentes —copiadas de la
consola, nunca de memoria— con la misma condición que los demás:

```json
"menu_ediciones": { ".read": "auth != null", ".write": "auth != null" }
```

Cuando las reglas cierren por uid (§4.4, paso 4), pasa a `auth.uid === '<uid>'`
como el resto.

**`menus_imprenta` (2026-11-22)**, la imprenta de menús compartida (§3.10), igual:

```json
"menus_imprenta": { ".read": "auth != null", ".write": "auth != null" }
```

Sin ella la imprenta sigue funcionando, pero guarda sólo en el aparato y lo
dice en su estado.

**Y una lección de método:** durante el diagnóstico se dio por cerrada la
escritura porque un `PUT` de prueba devolvía 401 — pero el path probado no
existía en las reglas, y por eso caía a la denegación por defecto. Los paths
reales sí tenían `.write: true`. **Probar contra un path inventado no prueba
nada**; hay que probar contra los que están en las reglas.

Comprobación desde afuera, sin credencial (los 14 deben dar 401):

```bash
DB=https://explora-cafe-orders-default-rtdb.firebaseio.com
for p in viajeros staffing comandas orders orders_history desserts eightysix          roster meta checklist_runs checklist_templates checklist_structure          checklist_summaries menu_ediciones; do
  printf "%-22s %s
" "$p" "$(curl -s -o /dev/null -w '%{http_code}' "$DB/$p.json?shallow=true")"
done
```

Los `sync_*.py` no se ven afectados: escriben con **service account**, que pasa
por encima de las reglas.

---

### 4.4 El gate de entrada: cuatro dígitos, una sola vez

**Qué resuelve.** La puerta de adelante que §9 tenía pendiente desde el inicio:
"poner una clave del salón —una vez por dispositivo, no en cada uso—".

**Cómo funciona.** El PIN no se compara con nada en el cliente: **se canjea por
una credencial real de Firebase**. Los cuatro dígitos pasan por PBKDF2-SHA256
(200.000 iteraciones, salt `ata-handbook/salon/2026`) y el hexadecimal que sale
*es* la contraseña del usuario `salon@ata-handbook.local`. Si el PIN está mal,
no hay sesión; sin sesión las reglas no devuelven nada — ni desde la app ni
desde la consola del navegador. **El PIN no está escrito en el HTML**: lo único
que viaja es el algoritmo para derivarlo.

**Por qué canjear y no comparar.** Un gate que compara un hash contra
`localStorage` es decorado: se saltea escribiendo una línea en la consola,
porque los datos ya estaban al alcance. Acá el gate no *decide* si te deja
pasar — es que sin la clave correcta Firebase no emite token y no hay nada que
leer. La diferencia entre un portero y un candado.

**Lo que esto es y lo que no.** Hay 10.000 PINs de cuatro dígitos y el atacante
puede derivarlos todos: el PBKDF2 encarece esa tabla, no la impide. La defensa
real es que **Firebase corta por IP tras un puñado de intentos fallidos**, y que
para siquiera empezar hay que conocer la URL y leer el fuente. Es la clave del
salón con el rate-limiter de Google detrás. No es un banco y no pretende serlo
— pero contra el estado anterior (abrir la URL y entrar) la diferencia es
categórica.

**La "una sola vez" es de Firebase, no nuestra.** `Persistence.LOCAL` guarda el
refresh token en IndexedDB y no vence. No hay lógica propia que lo imite: el
garzón teclea cuatro dígitos el primer día y al reabrir la sesión ya está
resuelta antes de que el gate llegue a dibujarse. La bandera `ata.gate.v1` en
`localStorage` **no** autoriza nada — sólo recuerda que este aparato entró
alguna vez, para decidir qué hacer cuando Firebase no contesta.

**Dónde vive.** Por encima del telón de intro (`z-index` 9995 contra 9990),
porque el telón se levanta solo a los 2,2 s pase lo que pase y no puede
destapar la app a alguien que todavía no entró. Hereda su fondo, su marca y su
regla dorada: no se siente como un login que apareció, sino como el telón
pidiendo cuatro dígitos. Teclado propio de doce teclas, no un `<input>` — en
iOS un input dispara zoom y el teclado del sistema tapa media pantalla.
Auto-submit al cuarto dígito: no hay botón "Entrar" que buscar.

**La trampa de la migración: los teléfonos que ya venían usando el handbook.**
Todos tienen una **sesión anónima persistida**, así que `onIdTokenChanged` les
entrega un usuario y el gate —que sólo se dibuja cuando *no hay* usuario— no
llegaba a aparecerles nunca. Habrían seguido con su token anónimo hasta el
momento de cerrar las reglas por uid, y ahí se habrían quedado con **la
pantalla vacía en pleno servicio, sin nada que les pidiera la clave**: justo el
desastre que el orden de despliegue existe para evitar. Ahora, si el usuario es
anónimo, se lo desloguea y se le pide la clave una vez, como a cualquier aparato
nuevo. El `signOut` vuelve a disparar el hook con `null`, que es lo que abre el
gate. La bandera `_GATE_DEGRADADO` distingue este anónimo *heredado* del
anónimo *deliberado* de la válvula de abajo — sin esa distinción, la válvula se
expulsaría a sí misma en bucle.

**Las cuatro puertas de escape, para no encerrar al lodge en hora de servicio:**

| Situación | Qué hace | Por qué |
|---|---|---|
| Firebase no contesta en 8 s | Si el aparato ya entró antes, pasa igual y trabaja con lo que el SW tenga cacheado. Si es nuevo, se queda en la puerta. | Un teléfono conocido sin red no es un intruso. Uno nuevo sin red no tiene con qué verificarse. |
| El SDK no cargó (CDN caído) | Mismo criterio. El submit responde "sin conexión", no "clave incorrecta". | Encontrado en el render de prueba: sin este brazo el gate no se dibujaba y **la app abría entera**. |
| WebCrypto no disponible | El submit responde "sin conexión" y deja un `console.error` que dice exactamente qué pasa. | `crypto.subtle` sólo existe en contexto seguro. En producción siempre lo hay; en QA local **no**, si se abre el `index.html` con `file://` o se entra por IP de la LAN desde el teléfono. Sin este brazo el gate contestaba "clave incorrecta" a un PIN correcto — la pista más cara de seguir. |
| Proveedor Email/Password apagado | Degrada a sesión anónima y deja entrar, con un `console.error` explícito. | Es el paso 1 del despliegue sin hacer. Volver al estado de ayer es malo; dejar al salón afuera a las 20:30 es peor. |

**QA local:** servir con `py -m http.server 3000` y entrar por
**`http://localhost:3000`**. Por `file://` o por IP de la LAN, WebCrypto no
existe y el gate no puede verificar nada.

**Orden de despliegue, no negociable** (misma lección que la capa de reglas):

1. En la consola de Firebase: habilitar **Email/Password** y crear el usuario
   `salon@ata-handbook.local` con la contraseña derivada del PIN.
2. QA en `staging` desde el iPhone — que un teléfono real entre y **quede**
   dentro tras cerrar y reabrir.
3. Recién entonces mergear a `main`.
4. Y sólo después cerrar las reglas por uid y apagar el proveedor anónimo.

Saltarse el paso 1 antes del 3 deja al lodge afuera en pleno servicio. La
constante `GATE_ON` en `index.html` es la válvula de emergencia: en `false` la
app se comporta exactamente como antes del gate.

**El paso 4 en concreto.** El uid del usuario está en la consola, en
Authentication. En las reglas vigentes —copiadas de la consola, nunca escritas
de memoria (la lección de §4.3)— cada `"auth != null"` pasa a
`"auth.uid === '<uid>'"`. Los `sync_*.py` no se ven afectados: escriben con
service account, que pasa por encima de las reglas. Y **antes de cerrar, que
los teléfonos del turno hayan entrado al menos una vez con la clave** — el
deslogueo del anónimo heredado los manda al gate solos, pero conviene que eso
pase con la app en la mano y no a mitad de un servicio.

**Para operar:** `ataPinPassword('1234')` en la consola del navegador devuelve
la contraseña que hay que pegar en Firebase — el modo de cambiar el PIN.
`ataGateReset()` olvida el dispositivo y vuelve a pedir la clave, para QA.
Ninguna de las dos filtra nada: quien tiene el fuente ya podía calcularlas.

---

### 4.5 El token vence en una hora y la PWA no se entera

**El bug que costó meses de vueltas (resuelto 2026-09-16).** El síntoma que se
reportaba una y otra vez: *"el tablet lleva rato abierto y no muestra datos de
PGO, o muestra los de antes; si recargo la página vuelven"*. Se había culpado al
cache del service worker y al estado en memoria (§ el fix de 2026-08-17), y las
dos veces se arregló algo real — pero el síntoma volvía.

**La causa verdadera es el token.** Las URLs REST llevan la credencial en el
query string (`?auth=<idToken>`), y ese token **vence en una hora**. El SDK lo
renueva solo y avisa por `onIdTokenChanged`, que era el ÚNICO lugar donde se
escribía `FB_AUTH_TOKEN`. Instalada como PWA la app no se cierra: se suspende, y
con ella los timers del SDK. Al volver después de horas la variable tiene un
token vencido, y cada GET contesta 401.

**Y el 401 entraba por la puerta de los datos buenos.** El cuerpo de error de
Firebase es JSON válido (`{"error":"Auth token is expired"}`), así que
`resp.json()` no se quejaba y nadie miraba `resp.ok`. El llamador hacía
`VIAJEROS_DATA = raw.habs ? raw : null` → **null**, y además
`VIAJEROS_LOAD_ERROR = false`: la app borraba los datos que tenía en pantalla y
declaraba que todo había ido bien. El botón de refresco repetía ese mismo
borrado en cada tap, que es por lo que no arreglaba nada.

Recargar funcionaba porque el arranque vuelve a mintear el token desde el
refresh token que `Persistence.LOCAL` guarda en IndexedDB.

**La solución, en tres piezas:**

1. **El token se le pide al SDK, no a una variable.** `fbTokenRefrescar()` llama
   `getIdToken()`, que devuelve el cacheado mientras sirva y renueva solo si
   venció — es barato llamarlo antes de cada fetch. `fbAuthInit()`, ya
   inicializado, pasa a significar "asegurá un token vigente": como todos los
   fetch ya lo esperaban, se arreglan todos sin tocarlos.
2. **`fbGetJson()` no miente.** Mira `resp.ok`, detecta el `error` del cuerpo, y
   ante un 401/403 fuerza la renovación y reintenta UNA vez.
3. **Un fetch caído ya no pisa memoria.** Sólo se escribe `VIAJEROS_DATA` cuando
   la respuesta vino bien; si falla se conserva lo que había y se marca el
   error. Mismo criterio en staffing.

`pwaRevalidar()` además renueva el token **aunque la revalidación caiga en el
margen de 60 s**: los módulos que escriben (comandera, checklist, rol, café)
arman su URL con `fbQS()` de forma síncrona y no esperan a `fbAuthInit()`, así
que sin eso mandarían el token vencido y comerían un 401 en silencio.

> **La lección general:** en esta app, `resp.json()` sin `resp.ok` es una
> trampa. Firebase responde los errores con 200-like JSON bien formado, y
> cualquier llamador que no chequee el status va a guardar un error como si
> fueran datos. Si se agrega un módulo que lea de Firebase por REST, que use
> `fbGetJson()`.

---

### 4.6 Fotos de viajeros: Storage, gate y purga (2026-11)

**El pedido.** *"Agregar fotos a cada tarjeta de viajero, con auto purga
después del check-out, fácil desde el computador."* Es para reconocer al
huésped: el garzón que lo ve llegar a la mesa sabe quién es y qué no come.
Son **datos personales**, y por eso cada decisión de abajo apunta a lo mismo:
que la foto exista lo justo, detrás de la misma llave que el resto.

**Decisiones del owner (2026-11-03), con preview:**

| Pregunta | Decisión |
|---|---|
| ¿Quién sube, cambia o borra? | **Cualquiera con el gate**, como las notas. El PIN supervisor está en el código público: sería fricción, no protección. |
| ¿Cuándo se purga? | **El día del OUT, pasada la hora de salida** (`outAt` de PGO); sin hora, **desde las 18:00**. |
| ¿Cómo se ve? | **En la fila**: redonda, 44 px, borde fino gold; la bandera baja a insignia; tocarla abre el visor. En la vista general, desde 2026-11-10, **una burbuja por persona con su miniatura** (ver "Las burbujas de la grilla", abajo); antes era sólo la marca `◉ N`. |
| ¿Cuántas? | **Una por viajero**; subir otra la reemplaza. |

**Dónde vive cada cosa.**

```
Storage  viajeros_fotos/{pid}/{ts}.jpg     los bytes (JPEG 640 px, ≤ 200 KB; ~60-90 KB)
         viajeros_fotos/{pid}/{ts}-m.jpg   la miniatura de la grilla (108 px, ~4 KB)
RTDB     /viajeros_fotos/{pid}             el índice {path, ts, out, outAt?, hab, autor?, w, h, _visto?}
```

Nunca en el repo (es público, §3.6). Nunca en `/viajeros/current`: el sync lo
pisa entero cada hora, y el `foto?` que el shape tenía reservado quedó sin uso.
Y nunca como data URL en la RTDB (como la carta editable, §3.7): el índice se
lee entero para la marca `◉ N`, y con la imagen adentro cada apertura de PGO
bajaría todas las caras. La clave es el `pid` de las notas (§4.1): la foto
sigue a la persona si la mudan de hab, y el que llega nunca hereda la del
anterior.

**Subir, desde el PC.** Tres caminos que terminan en la misma función
(`vjFotoSubir`):

- **Soltar** la imagen sobre la fila del viajero (toda la fila es zona, con un
  contorno fino al pasar).
- **Ctrl+V**: va al visor abierto, al panel "+ foto" abierto o, si la hab
  tiene una sola persona a la vista, a ella. Sin destino claro se ignora, y un
  pegado de texto sigue su camino (una nota, el buscador).
- El panel **"+ foto"**: un `<label>` que abre el selector; en el iPhone,
  fototeca o cámara.

Un archivo que cae dentro del módulo pero fuera de una fila no hace que el
navegador abra la imagen y se vaya de la página. La imagen se achica en el
cliente (canvas → JPEG, lado mayor 640 px, calidad 0,8 → 0,5 hasta entrar en
200 KB; hasta 2026-11-10 eran 800 px y 450 KB, ver abajo). Sale **sin EXIF**: ni GPS ni modelo de cámara viajan. Se decodifica
por `<img>` y no por `createImageBitmap` porque así respeta la rotación de las
fotos del iPhone. Un HEIC en Chrome/Windows no decodifica, y avisa.

Orden de escritura: Storage → RTDB. Si la RTDB rechaza, se borra lo subido:
una foto sin índice no la ve nadie ni la borra nadie. Reemplazar es subir con
otro nombre (`{ts}.jpg`) y borrar la vieja, así un teléfono con la vieja en
memoria nunca muestra la cara equivocada. Borrar pide dos toques y va al revés:
primero los bytes, después el índice.

**Ver.** El índice viaja con `viajerosFetch` (un GET más, junto a notas y
quincho). La cara se dibuja con su hueco fijo y la imagen se parcha en el lugar
al llegar (`vjFotoParchar`): nada se mueve bajo el dedo. Se baja con
`Authorization: Firebase <token>` y se muestra como blob, como las capturas de
Recepción. **Sólo en memoria**, a propósito: un Cache API la dejaría en el
disco del teléfono después de la purga. La foto crece 6 px hacia el margen y no
hacia el texto: el nombre arranca en la misma x con o sin foto. El visor vive
en `<body>`, fuera de `#vj-body`, para que el polling no se lo cierre a quien
está mirando. Una foto vencida **no se muestra** aunque la purga no haya pasado
todavía (`vjFotoDe`).

**La purga, del lado servidor.** `purgar_fotos()` en `sync_viajeros.py` corre
en cada pasada del cron (cada hora), con el service account y después de
publicar el roster:

| Caso | Qué hace |
|---|---|
| En casa, antes del corte | Refresca `_visto` y, si PGO lo cambió, `out`/`outAt` (estadía extendida). |
| En casa, pasado el corte | Borra Storage y después el índice. |
| Fuera del roster, pasado el `out` guardado | Borra. |
| Fuera del roster antes del OUT (se fue antes) | Borra a las **24 h** del último `_visto` (o del `ts` de subida). Un sync con roster incompleto no borra nada. |
| Roster vacío | **No purga nada** (la regla de las notas). |
| Archivo en Storage sin índice, de más de 2 h | Lo borra (subida a medias, reemplazo que no alcanzó a borrar la vieja). |
| Índice sin archivo, de más de 2 h | Borra el índice. |

El corte (`foto_corte` en Python, `vjFotoCorte` en JS) es **la misma regla en
los dos lados**: si cambia una, la otra. La decisión es una función pura
(`decidir_foto`), probada con 13 casos borde, y la purga entera se probó con la
red simulada. Nunca tumba el sync: un error queda en el log y se reintenta en
la corrida siguiente. `--fotos-simular` loguea qué borraría sin borrar (el doc
del roster sí se escribe). Los logs llevan pid y motivo, nunca la imagen.

**La red de abajo, en el cliente**, como las otras auto-purgas (§4): quien abre
PGO borra lo vencido (`vjFotosPurgaCliente`), **sólo si el día del aparato
coincide con el del reporte**; un teléfono con la fecha corrida no borra nada.
Ojo con las pruebas en una rama: **el cron corre el script de `main`**, así que
la purga del servidor de un cambio sólo arranca con el merge.
Y por debajo de todo, una **regla de ciclo de vida del bucket** (aplicada el
2026-11-03) borra lo que haya en `viajeros_fotos/` a los 30 días, pase lo que
pase con el cron.

**Reglas.** Publicadas por el owner el 2026-11-03 y verificadas desde afuera
(sin sesión: RTDB 401; Storage 403 al ver, subir y borrar; listar, rechazado).
El texto exacto y la verificación están en `docs/reglas-viajeros-fotos.md`.

- RTDB: `.read/.write` con sesión y forma fija (`path` sólo dentro de la
  carpeta de ese `pid`, `out` con forma de fecha, `$otro: false`).
- Storage: `get` con sesión y **`list` nunca**: sin el nombre exacto, que sólo
  está en el índice, no se llega a una foto. `create` sólo `{13 dígitos}.jpg`,
  `image/jpeg` y < 500 KB; sin `update`; `delete` con sesión.
- **CORS: nada que tocar.** El endpoint v0 de Firebase Storage responde el
  preflight y las subidas/borrados con `Access-Control-Allow-Origin: *` por su
  cuenta (medido 2026-11-03); el CORS del bucket (§3.4, sólo `GET`) sigue
  haciendo falta para la descarga con `?alt=media`, y ya estaba.
- El script suma el scope `devstorage.read_write` al mismo `FIREBASE_KEY`. Si
  el log dice `no pude listar Storage (403)`, al service account le falta
  `roles/storage.objectAdmin` sobre el bucket. Ningún secret nuevo.

**Las burbujas de la grilla (2026-11-10).** El pedido: ver las caras sin abrir
la hab, sin sumar carga al arranque. Cada persona de la tarjeta es una burbuja
de 34 px con el primer nombre abajo (`vjBurbuja`). Con foto: la miniatura, el
borde gold y la bandera de insignia, como en la fila. Sin foto: la bandera
adentro y borde neutro; **nunca iniciales** (las esferas de iniciales ya se
habían sacado por crípticas). El hueco es fijo y la imagen se parcha al llegar.
La marca `◉ N` se fue: la cara ya está a la vista.

- **Por qué una miniatura aparte.** La grilla con la foto entera bajaría ~90
  fotos cada vez que se abre PGO. Dentro del índice tampoco: `viajerosFetch`
  corre en el boot y en cada refresco. La `-m.jpg` sale del mismo canvas al
  subir (`vjFotoMiniDe`, achicando a mitades) y sube **antes** del índice. Si
  falla, la foto sube igual. **El índice no cambia**: la ruta de la miniatura
  se deriva de la de la foto (`vjFotoMiniPath`), así que la RTDB no se tocó.
- **Cuándo se pide.** Nunca en el arranque. Después de cada repintado,
  `vjMiniObservar` mira las burbujas con un `IntersectionObserver`: sólo las
  tarjetas a la vista (con la tab oculta, ninguna), de a 4 (`vjMiniBombear`),
  en memoria como las fotos. Si la foto entera ya está en memoria, la burbuja
  la usa.
- **Fotos de antes (o -m que no subió).** Un 404 la marca como faltante y un
  **PC** (`vjImpCabe`, nunca el teléfono, que pagaría con datos) baja la foto,
  saca la miniatura y la sube, de a una y una vez por sesión
  (`vjMiniRellenar`). En un teléfono, mientras tanto, la burbuja es el aro gold
  vacío.
- **Borrar y purgar.** Borrar, reemplazar o deshacer una subida también borra
  la `-m`. En el servidor, `foto_mini()` la borra con su foto y no la cuenta
  como huérfana mientras la foto viva; una `-m` sin foto se va a las 2 h como
  cualquier huérfana (probado con la red simulada).
- **Reglas.** Storage necesita el `create` nuevo (la `-m`, < 24 KB), que
  publica el owner: `docs/reglas-viajeros-fotos.md` §2. Sin él nada se rompe:
  la miniatura no sube y queda la bandera o el aro vacío.

**La foto entera bajó a 640 px / 200 KB (2026-11-10).** La cara viene de un
escaneo o de una foto de celular recortada y rara vez trae más detalle que eso;
en el visor del iPhone (~360 pt) sigue nítida. Vale también para el importador,
que recorta hasta `VJ_FOTO_LADO`. Las fotos ya subidas quedan como están y se
purgan en días.

**Válvula `VJ_FOTO_ON`** (STATE TOP): en `false`, la ficha queda exactamente
como antes y no se pide nada.

**Idioma: sólo ES** (operativo): claves `vjFoto*` sólo en `UI.es`.

### 4.7 Importar rostros: del .zip de la oficina a las fichas (2026-11)

**El pedido.** Que el traspaso de fotos siga siendo manual y controlado en la
oficina, pero en una pasada al día y no ficha por ficha. La oficina archiva en
SharePoint un escaneo de pasaporte o cédula por viajero, con el nombre y el
**CRS** en el nombre del archivo.

**Decisiones del owner (2026-11-04):**

| Pregunta | Decisión |
|---|---|
| ¿Script en el PC o en el Handbook? | **En el Handbook**, en el navegador. Ni Python ni nada que instalar (IT no lo autoriza), y ningún token guardado en un archivo: usa la sesión del gate. |
| ¿Cómo llega la carpeta? | **El .zip que baja SharePoint**, arrastrado al panel. Leer el link directo exigiría registrar una app en Azure (permiso de IT). |
| ¿Cómo se encuentra la cara? | **Recorte fijo por formato** (opción A), sin dependencias, con ajuste a mano. Pasaporte y cédula. |
| ¿Quien ya tiene foto? | **Se salta.** Marcarla a mano la reemplaza. |
| El botón | **«Importar rostros»**, sólo en el PC (puntero fino), en la vista Viajeros. |

**El cruce.** El sync guarda el `crs` de cada viajero (§4.2, `confirmationNumber`
de PGO, uno por persona). El nombre del archivo es libre —"Aditya … crs
3481310", "Crs 3514951 hui feng 2", "cynthia Crs 601277867"—, así que se prueba
**cada secuencia de dígitos** contra los CRS del día. El nombre escrito sólo
controla: tiene que estar el **nombre de pila** (o dos palabras del nombre).
Caso real de la primera carpeta: los dos Smith con el CRS de uno solo. Si el
nombre no calza y en la misma hab hay **una** persona cuyo nombre sí, se le
asigna a ella y la tarjeta va a revisar, desmarcada. Entre dos archivos de la
misma persona, el principal es el que no trae números de más (el " 2").

**«¿De quién es?» — el rotulador (fase 2, 2026-11-05).** El nombre de cada
tarjeta es un **buscador** (`vjImpBuscar`): palabras del nombre desde su
comienzo (con una letra de diferencia si es larga: "GLASSMAN" ↔ "Glasman",
`vjImpCasi`), 1-3 dígitos = hab, 4 o más = pedazo del CRS. Busca entre los que
están en casa y **las llegadas de mañana** (`doc.llegadas`, §4.2) —
`vjImpGente()` junta ambos; las de hoy ya vienen en `habs`—. Con el campo
recién enfocado ofrece la hab del archivo (lo más probable: el acompañante;
recepción a veces nombra los archivos de la pareja con el CRS de uno solo). Con
teclado se rotula la carpeta entera: escribir, ↑↓, **Enter asigna y salta a la
siguiente tarjeta sin dueño**; Escape cierra la lista, no el panel. La lista
flota encima de la grilla (absoluta): nada se corre.

Asignar es decidir: se borran las dudas de nombre, la tarjeta queda marcada
(salvo que pise una foto ya puesta o choque con otro archivo de esa persona) y
**no cambia de grupo ni de lugar**: se repinta donde está con su alto
conservado (`vjImpAsignar`). Si arma un choque, el "segundo archivo" es la
tarjeta recién tocada (`aMano` guarda cuándo). Los motivos se derivan del
estado (`vjImpMotivos`), no se guardan, así que cambian solos.

**Todos los archivos son tarjeta.** Antes, lo que no cruzaba era una línea de
texto; ahora se abre igual y va a **«sin asignar»**: sin CRS en el nombre, o
con uno que no es de nadie en casa ni de las llegadas. El `AAAAMMDD` que pone el
escáner ("Escáner_20261104 (4).png") no cuenta como CRS (`vjImpEsFecha`). Se
quitó el aviso de "documento parado": los escaneos reales son la hoja A4 entera
y salía en todas.

**Guardar con nombres** (`vjImpGuardar`): los ORIGINALES (pasaporte + PDI),
byte a byte, con el nombre que pide la oficina — `CRS 713613673_NOMBRE_APELLIDO`
y la extensión original (`vjImpNombreArchivo`; mayúsculas, sin tildes, `_`).
La oficina no tiene la carpeta de SharePoint sincronizada: baja al escritorio y
sube por la web. Por eso, en Chrome/Edge, `showDirectoryPicker` escribe los
archivos sueltos en una carpeta que se elige (o crea) en el Escritorio, lista
para arrastrar a SharePoint; lo que ya está ahí no se pisa, se numera " (2)".
Si el navegador no deja elegir carpeta, va un .zip "stored" armado a mano
(`vjImpZipArmar`, CRC32 propio, nombres UTF-8) a Descargas. Nada de esto sube:
los pasaportes no salen del computador. Subir la cara al Handbook sigue siendo
aparte (la casilla de cada tarjeta) y funciona también para quien llega mañana
(`vjFotoSubir` recibe `opts.tr`; la purga del servidor lo cuenta presente).

**Giro libre (QA del owner, 2026-11-05).** Un escaneo torcido no se arregla
con 90°. Una perilla sobre el borde del círculo marca "arriba" del documento y
se arrastra alrededor (medio grado de paso); Shift + rueda gira medio grado;
doble clic endereza a la vuelta recta; «girar» sigue dando 90°. El giro ya no
se hornea en un canvas: `vjImpDibujarCara` aplica la transformación al dibujar,
tanto la vista previa (desde `it.base`) como el recorte final (desde la imagen
original, a resolución nativa). El recorte vive en el espacio del documento
girado — la caja que lo contiene (`vjImpDims`) — y `vjImpDeDoc`/`vjImpADoc`
pasan de un espacio al otro. Girar es alrededor del centro del recorte
(`vjImpRotarA`): la cara queda donde está y la hoja gira debajo.

**Dos rostros de un archivo: «duplicar».** Recepción a veces escanea dos
pasaportes en una hoja. «duplicar» crea una tarjeta gemela al lado
(`vjImpDuplicar`): mismo `blob`, su propio recorte, giro y dueño, y la **hoja
entera** a la vista — la detección de documento se queda con un solo bloque de
tinta y puede haber dejado afuera al segundo pasaporte (pasó en la prueba) —, a
más resolución de vista previa (`VJ_IMP_PREV_HOJA`). Arranca en el mismo punto
que la original y el foco va a su buscador. Al guardar con nombres salen dos
copias idénticas del original, cada una con su CRS y su nombre; cada cara sube
a su ficha. «quitar copia» la saca (el archivo no se toca).

**Los grupos de la grilla:** listas (marcadas) · para revisar (baja resolución,
nombre que no calza, CRS de otro, segundo archivo) · sin asignar · ya tienen
foto. Lo de pasado mañana entra mañana; como lo ya subido se salta, se puede
soltar la carpeta entera cada día.

**El recorte.** La multifuncional entrega la hoja entera: primero se ubica el
documento sobre el blanco (proyecciones de tinta por fila y columna), por su
forma se distingue cédula (≈1,59) de pasaporte (≈1,42) y se toma la zona de la
foto según ICAO 9303 (`VJ_IMP_FORMATOS`, **por calibrar con escaneos reales**),
cuadrada y con margen —"PP antes que PPP": la ficha lo muestra en un círculo—.
La vista previa sale de una copia chica del documento; **la cara final se corta
del original, a resolución nativa** (nunca agrandada; tope `VJ_FOTO_LADO`, 640 px). Bajo 300 px
nativos, aviso de baja resolución: viene del escaneo, no se arregla después.
En la grilla: arrastrar mueve, la rueda o + / − acercan, «girar», «centrar».

**El .zip, sin librerías.** Directorio central leído por pedazos (`Blob.slice`,
nunca el archivo entero en memoria), ZIP64 incluido; método 0 (así guarda
SharePoint los JPEG) o deflate con el `DecompressionStream` del navegador. PDF
y otros se cuentan y se ignoran.

**La subida.** De a una, en fila, por el mismo `vjFotoSubir` (que ahora acepta
`{silencioso, autor}` y devuelve si quedó guardada): mismas reglas de Storage,
JPEG sin EXIF, índice con el OUT, purga después del check-out. Firma
`importador` (o `importador · firma`). Una que falla queda marcada y "Subir" la
reintenta. Los escaneos **nunca salen del PC**: sólo viaja la cara recortada,
y al cerrar el panel todo se olvida. El panel vive en `<body>` (el polling no
se lo lleva) y no se cierra con un clic afuera.

**Válvula `VJ_IMP_ON`** (STATE TOP). **Idioma: sólo ES** (claves `vjImp*`).

### 4.8 Tarjetas para el mural del comedor (2026-11-23)

**El pedido.** El comedor tiene un mural con una tarjeta por viajero con
restricción (foto, nombre, HAB, OUT, restricción) que se armaba a mano en un
Excel cada día. El botón **«tarjetas mural»** (vista Viajeros, cualquier
aparato) las arma solas en una pestaña nueva: hojas carta de **2 × 4**
(94 × 60 mm, para recortar), con la misma grilla de casillas del Excel.

- **Quién lleva tarjeta:** todo viajero del roster con `obs` y que no se fue
  ya hoy (`vjYaSeFue`). La restricción es `obs` **tal cual** — los tags
  filtran, no afirman: sin `obs` no hay tarjeta.
- **Fotos:** la cara de §4.6 (la del blob en memoria o bajada con el token),
  convertida a data URL: la hoja no depende de la pestaña de la app ni del
  token. Sin foto, la casilla sale en blanco para pegar una a mano.
- **La hoja:** checkbox por tarjeta + «Todas / Llegan hoy / Ninguna» (llegan
  hoy = `in` igual al día del reporte); se imprimen sólo las marcadas. Todo
  texto se corrige con un clic, y la foto se cambia con clic o arrastrando una
  imagen (sólo en esa hoja, no se sube). Nada se trunca: la restricción baja de
  15 a 7 pt y el nombre de 12 a 8 pt (luego parte en dos líneas) para caber.
- **La ventana se abre antes de bajar las fotos** (después de un `await` el
  navegador ya no la cuenta como parte del clic y la bloquea) y se escribe al
  final; si se cerró en el intento, cae a `qnAbrirHtml`.

Idioma: sólo ES (`vjTarjBtn`). Sin escrituras a Firebase.

---

## 5. El patrón "módulo"

Cada feature operativo del programa (staffing, desserts, café orders,
comandera) sigue **el mismo patrón estructural**. Esto es lo que hace
el código predecible:

```
┌─ STATE TOP ─────────────────────────────────────────┐
│ const MODULE_PATH = 'firebase/path'                  │
│ const MODULE_RETENTION_MS = ...                      │
│ let   MODULE_DATA = null                             │
│ let   MODULE_VIEW = 'default'                        │
└──────────────────────────────────────────────────────┘
              │
              ↓
┌─ MÓDULO (más abajo en el script) ───────────────────┐
│ // Comentario de contrato: path, shape, lifecycle    │
│                                                       │
│ function moduleFetch()    { /* REST GET */ }         │
│ function moduleRender()   { /* DOM write */ }        │
│ function modulePersist()  { /* REST PATCH/PUT */ }   │
│ function modulePurge()    { /* eventual cleanup */ } │
│                                                       │
│ setInterval(...)          // polling / tick          │
│ onI18nChange(moduleRender) // hook registry          │
└──────────────────────────────────────────────────────┘
              │
              ↓
┌─ BOOT (al final del script) ────────────────────────┐
│ moduleFetch()                                         │
└──────────────────────────────────────────────────────┘
```

Lo importante: el **STATE TOP** está en la parte superior del script,
con un comentario muy explícito de "hard rule, not a suggestion". Las
funciones pueden vivir donde quieras (se hoistean). El estado, no.

> **Esta regla nació de un bug real.** Una vez declaré un `let` del
> staffing module en medio del script y la función `staffingRender()`
> se llamó desde `setLang()` ANTES de que esa línea se ejecutara. JS
> tira `ReferenceError`, haltea TODO el script, y todos los `let`/`const`
> declarados DESPUÉS quedan en Temporal Dead Zone para siempre. La
> consecuencia: tabs vacías al hacer click, módulos enteros no funcionan.
> La regla salió de esa cascada.

### Sub-patrones recurrentes

**Clavar el ancla: cambiar el alto sin mover lo que el dedo va a tocar.**
`comandaPinAncla(sel, patch)` mide el Y de un elemento ancla, corre el patch, lo
vuelve a medir y corrige el scroll en la diferencia. Lo que se corre es todo lo
demás; el ancla queda quieta en pantalla.

```js
comandaPinAncla('#cmd-kbd', () => { ESTADO = nuevo; comandaPatchSearchPanel(); });
```

Dos detalles que no son opcionales:

- **El ancla se pasa por selector y se RE-CONSULTA después del patch.** Guardar
  el nodo sólo funciona si el patch no lo reemplaza. Cierto para un patch
  parcial, falso para un `innerHTML` completo — y ahí la medición "después" cae
  sobre un nodo detached y devuelve cero.
- **Si el ancla todavía no existe, se ancla a otra cosa.** Al abrir el teclado,
  el ancla es la barra de búsqueda: lo que está *arriba* de ella no cambia.

Es la versión dinámica de la regla de §6 "nada se mueve bajo el dedo": cuando
reservar alto fijo cuesta demasiado espacio en blanco, se compensa el scroll.


**i18n hook registry** (`__i18nHooks` + `onI18nChange`). En lugar de que
`setLang()` conozca a cada módulo por nombre, los módulos se registran
solos. `setLang` itera el array con try/catch — un módulo roto no
arrastra a los otros.

```js
// Cada módulo, al final de su bloque:
onI18nChange(comandaRender);

// En setLang:
__i18nHooks.forEach(fn => { try { fn(); } catch(e){ console.warn(...); } });
```

**Traducción de contenido: overlay por id, no campos por idioma.** El
diccionario `UI` cubre los rótulos; el *contenido* (platos, vinos, guiones)
vive en overlays paralelos —`DISH_TRANS`, `WINE_TRANS`, `GUION_TRANS`—
indexados por idioma y por id. `getDishTr(d)` mergea el overlay sobre el plato
y devuelve un objeto con la misma forma:

```js
function getDishTr(d){
  const tr = DISH_TRANS[currentLang]?.[d.id];
  return tr ? {...d, ...tr, why:{...d.why, ...tr.why}} : d;
}
```

Se eligió así, y no con campos `name_en`/`name_pt` dentro de cada plato, por
dos razones: el array de datos se lee como la carta (una línea por plato, sin
triplicar cada campo), y **un idioma que falta degrada al español en vez de
romper** — el merge simplemente no encuentra overlay y devuelve el original.

> **La trampa: el merge hay que consumirlo.** Un render que recibe `d` y lee
> `d.dietNotes` o `d.short` se ve perfecto en español y se queda en español en
> EN/PT, sin error ni síntoma visible. Pasó con las notas de `'*'` y con el
> nombre del plato hermano (💡), que hasta 2026-09-15 salían siempre en
> español. Regla: **dentro de un render, todo texto sale de `tr`, nunca de
> `d`.** De `d` salen sólo los datos que no son texto — la matriz `diet`, el
> `id`, la `photo`.

**La búsqueda indexa los tres idiomas, no el activo.** `menuRenderSearch`
mete en el índice el original y los overlays `en`/`pt` de cada plato. El caso
que lo justifica es el de hora pico: el garzón tiene la app en español y el
viajero dice "cauliflower". Buscar en el idioma del huésped tiene que caer en
el plato igual; los resultados se muestran en el idioma activo.

**Optimistic UI + write queue coalescente.** El usuario tapea, el render
se actualiza al frame siguiente; la escritura a Firebase corre en
background. Si tapeas 5 productos rápido, no se disparan 5 PATCHes en
paralelo: la cola coalese y manda uno solo con el estado final.

```js
let _CMD_WRITE_PENDING  = null;
let _CMD_WRITE_INFLIGHT = false;

function comandaPersist(patch){
  _CMD_WRITE_PENDING = Object.assign(_CMD_WRITE_PENDING || {}, patch);
  if (_CMD_WRITE_INFLIGHT) return;            // active loop will pick it up
  return _comandaPersistDrain();
}
```

**Polling con skip-on-interaction.** El polling de sincronización entre
dispositivos NO re-renderea si el usuario está interactuando (input
con focus, gesto reciente). 2.5 segundos de calma y la sincronización
resume.

**Source Resolvers** (E-Check). El catálogo del comandera no está
hardcodeado: es un array de "fuentes" cada una con un resolver. Para
agregar jugos al programa son DOS líneas, una para los datos y otra
para registrar el resolver.

```js
const COMANDA_SOURCES = [
  { key:'dishes',    labelKey:'cmdSourceDishes',    icon:'🍽',
    items: () => DISHES.filter(...).map(...) },
  { key:'wines',     labelKey:'cmdSourceWines',     icon:'🍷',
    items: () => WINES.map(...) },
  // ↓ agregar familia nueva aquí:
  // { key:'juices', labelKey:'cmdSourceJuices', icon:'🥤',
  //   items: () => JUICES.map(...) }
];
```

**Park / place** (alojar un nodo con estado vivo dentro de un render que
usa `innerHTML`). El módulo `winetips` tiene estado que no vive en
variables sino **en el propio nodo**: un timer de 15 s, la animación del
hilo dorado y el cross-fade. Cuando pasó a mostrarse dentro del listado de
platos (§3.1), apareció el conflicto: `renderDishes()` reescribe
`grid.innerHTML`, y todo nodo que esté adentro se destruye.

La solución no es re-crearlo (perdería el estado) sino **moverlo**:

```js
// El HTML del menú sólo deja un HUECO vacío…
function winetipsSlot(){ return '<div id="winetips-slot"></div>'; }

// …y el nodo real entra y sale de él. appendChild MUEVE, no clona:
// conserva listeners, timers y animaciones en curso.
function winetipsPark(){    // ANTES de cada innerHTML → a la casa oculta
  const n = document.getElementById('winetips');
  const home = document.getElementById('winetips-home');
  if (n && home && n.parentNode !== home) home.appendChild(n);
}
function winetipsPlace(){   // DESPUÉS del render → al hueco, si lo hay
  const n = document.getElementById('winetips');
  const slot = document.getElementById('winetips-slot');
  if (n && slot && n.parentNode !== slot) slot.appendChild(n);
}
```

> **El park es la mitad que se olvida.** Sin él, el primer render se ve
> perfecto —el nodo entra al hueco— y **el segundo lo mata**: el
> `innerHTML` lo borra con el resto y a partir de ahí `getElementById`
> devuelve `null` para siempre. El bug no se ve en pantalla al primer
> vistazo; se detecta consultando el DOM tras varios renders seguidos.
> Regla: **park antes de tocar `innerHTML`, place después.** Ambas
> idempotentes, así llamarlas de más no cuesta nada.

Cuando no hay hueco (Bar, búsqueda, otra tab) el nodo se queda en su
contenedor "casa" oculto, que existe justo para eso.

**DOM diff** (no innerHTML completo). En la cola del barista, en lugar
de reescribir todo el listado en cada update, el render diff-ea: solo
agrega tarjetas nuevas, anima la salida de las que se completaron, y
deja intactas las que ya están en pantalla. Conserva el scroll, el
estado abierto/cerrado, y evita el "flash" que destruye gestos.

---

## 6. Convenciones que valen la pena

| Convención | Por qué importa |
|---|---|
| Toda string de UI vive en el diccionario `UI` con 3 idiomas | Cambiar un texto no requiere tocar HTML. `setLang()` corre en boot y refresca todos los labels desde el diccionario. |
| `setLang()` se llama en boot con el idioma activo | Garantiza que el primer paint use el diccionario, no el texto hardcoded del HTML. Si en el futuro cambias una string sin tocar el HTML, igual aparece bien. |
| Cualquier `let`/`const` accesible desde `setLang()` o el boot va en STATE TOP | Evita el bug TDZ que halta el script entero. |
| Cada módulo abre con un comentario de contrato | Path en Firebase, shape del documento, ciclo de vida. Cuando vuelvas en 6 meses, no tienes que grep para entender. |
| Reuso de componentes entre módulos | El numpad del PIN del Café se reusa en E-Check. Los modales (note edit, full view) comparten estilos. Los timers de "elapsed time" del barista y del E-Check usan la misma lógica de color (gold → naranja → rojo). |
| Acentos de color como lenguaje visual | **Gold (`--gold #BA7517`) = acción primaria y estado activo** · Azul = modifier seleccionado (leche, comensal activo) · Coral/salmón = alergia · Dorado apagado = preferencia de dieta · Iris (`--iris #7F77DD`) = condición médica (diabético, embarazada) · Verde = sin alcohol · Sienna (`#c75c2a`) = brand mark (ATA) |
| Sobre gold va texto OSCURO (`#15110d`), nunca blanco | Medido: blanco sobre `#BA7517` da 3.72:1 y **no pasa WCAG AA** (pide 4.5); `#15110d` da 5.04:1. Aplica a todo relleno gold — botones primarios, riel de días, segmentos activos. |
| Un token nombra lo que VALE | `--wine-red` valía `#7F77DD`, que es periwinkle, y encima hacía dos trabajos sin relación (acción primaria y categoría "condiciones"). Un nombre que miente es como se desvía una paleta: nadie audita un token que "ya existe". Se partió en `--gold` para la acción y `--iris` para la categoría. |
| Un tag DERIVADO no se presenta como hallazgo | Los tags de dieta de PGO salen de regex sobre texto libre sin detección de polaridad (`FOOD_TOPICS`): "prefiere leche de almendras" cae como restricción de frutos secos. Contar algo lo convierte en afirmación, así que a nivel panorama se muestra `tr.obs` **verbatim**; el tag sirve adentro de la ficha, donde tiene contexto. |
| Todo `position:fixed` anclado arriba suma `env(safe-area-inset-top)` | Bug real (2026-09-15): el toggle de idioma vive FUERA de `.app` a propósito (para que el `fixed` sea relativo al viewport), así que no hereda su padding de safe-area. Con `viewport-fit=cover`, instalada como PWA sus `top:13px` se medían desde el borde físico y caían dentro de la isla: la hora y la batería lo tapaban. **En el navegador el inset vale 0, así que el bug es invisible sin instalar la app** — se descubrió en el iPhone del owner, no en QA. |
| El contenido que pasa por debajo de la status bar necesita un scrim | Con `viewport-fit=cover` el contenido scrollea bajo la barra del sistema — correcto y buscado. Falta lo que hace toda app nativa: `.app-scrim`, banda difuminada de alto `env(safe-area-inset-top)`, hermana de `.app` (no adentro) y con `z-index` bajo el toggle de idioma. **Mide 0 en el navegador: sólo se ve instalada como PWA**, así que es QA de iPhone, no de headless. |
| `minmax(0,1fr)` en el track NO alcanza: el item también necesita `min-width:0` | Un item de grid que además es contenedor flex conserva `min-width:auto` y no baja de su `min-content`, así que desborda su columna aunque el track pueda encoger. Costó una tarde en el diagrama de mesa. Vale para cualquier banda de texto largo dentro de un grid. |
| `overflow-x: clip` (no `hidden`) en html+body para matar el side-scroll en iOS | Bug real (2026-06-22): `hidden` no impide el paneo lateral en iOS Safari cuando un descendiente desborda por pocos px. `clip` no crea contenedor scrolleable ni admite pan táctil. Se deja `hidden` antes como fallback. El scroll-x propio de `.main-tabs` (su `overflow-x:auto`) no se ve afectado. |

---

## 7. Cómo extender el programa (recetas concretas)

### Receta 1: Agregar un plato al menú

```js
// Buscar el array DISHES y agregar:
{
  id: 'd61',                              // único
  day: '3',                               // D1 / D2 / D3 / D4
  service: 'Cena',                        // 'Almuerzo' / 'Cena' / 'Almuerzo y Cena'
  course: 'Plato principal',              // 'Entrada' / 'Plato principal' / 'Postre'
  name: 'Pulpo a la parrilla',
  desc: 'Descripción del plato. Alérgenos: Mariscos.',
  allergens: ['Mariscos'],
  wines: ['talinay', 'aquitania'],        // ids de WINES que maridan
  why: {
    talinay: 'Salinidad cítrica para el pulpo.',
    aquitania: 'Volumen del Chardonnay con la grasa del marinado.'
  }
}
```

Listo. Aparece en el menú del Día 3, cena, plato principal, con los
maridajes wireados a la ficha de cada vino.

### Receta 1b: Agregar un plato con matriz de restricciones

Los platos del cambio de menú 2026 viven en arrays propios —almuerzo:
`MENU_BUFFET`, `MENU_SOPAS`, `MENU_PRINCIPALES`, `MENU_POSTRES`; cena:
`MENU_CENA_PAN`, `MENU_CENA_MINI`, `MENU_CENA_PRINCIPALES`, `MENU_CENA_POSTRES`—
que se empujan a `DISHES` al final del bloque de datos (`menuToDish`), más
`BAR_DISHES` para la carta fija del bar. Ids: `bf`/`pr`/`po` en almuerzo,
`mc`/`prc`/`poc` + `cn-pan` en cena (`{prefijo}{día}-{slot}`).

```js
{
  id:'bf1-hojas',            // id estable y legible (no correlativo)
  day:'1',                   // DÍA DEL DOCUMENTO — pasa por MENU_CYCLE_OFFSET
                             // al entrar a DISHES; hoy el offset es 0, así que
                             // coincide con el día de la app (la cena suma
                             // además MENU_CENA_OFFSET, §3.1)
  slot:'hojas',              // slot fijo: ver BUFFET_SLOTS / POSTRE_SLOTS
  recipeDay:'1',             // ficha técnica de cocina (≠ día de servicio)
  name:'César de Lechuga Costina, Pollo Ahumado y Pan Gratato',
  short:'César',             // nombre corto para la ficha y la comanda
  diet:{veg:0, vgt:'*', pesc:1, mar:1, fs:1, lac:0, ge:0, gs:'*', halal:1},
  dietNotes:{ vgt:'Sin el pollo ni el pan gratato...' },   // obligatorio si hay '*'
  brief:'…',                 // explicación breve — se dice en voz alta
  extended:'…',              // explicación extendida — se lee si preguntan
  photo:'assets/menu/x.jpg', // OPCIONAL: foto del montaje (ver abajo)
  barTwin:'bar-cesar'        // 💡 hermana en la otra carta (o lunchTwin)
}
```

Reglas duras al cargar la matriz:

1. **Se transcribe, no se infiere.** El eje que el documento del asesor no
   declara se **omite** — se verá como "sin dato · consultar cocina". Escribir
   un `1` que nadie verificó es el único error de esta feature que puede
   terminar en un plato servido a quien no debía.
2. **Todo `'*'` exige su entrada en `dietNotes`.** Un asterisco sin la acción
   que lo resuelve no le sirve a nadie en hora de servicio.
3. **`COURSE_ORDER` tiene una copia** en `COMANDA_SERVICE_ORDER`. Si agregás un
   curso, tocá las dos. `'Buffet'` está excluido del catálogo del Comande a
   propósito: es autoservicio, nunca entra en una comanda.
4. **Las fotos del día se precargan solas.** `menuWarmPhotos()` corre al
   principio de `renderDishes()`: mira el día del selector y el servicio
   activo, y pide en segundo plano las fotos de esos platos —sólo esas—. Con
   la imagen ya en el cache del browser, abrir la ficha es instantáneo. Es
   deliberado que NO precargue el handbook entero: se paga el ancho de banda
   del día que se está mirando y nada más. Corre en `requestIdleCallback`,
   cada URL se pide una vez por sesión (`MENU_PHOTOS_WARMED`), y se apaga sola
   con `saveData` o en redes 2g. Como pasa por el service worker, la precarga
   además deja el día cacheado para cuando el wifi del lodge se caiga.
5. **`menuToggleGuion` NO redibuja la grilla.** Es la única función del módulo
   que parchea el DOM en vez de reescribir el `innerHTML`, y tiene una razón:
   con la foto adentro, un `renderDishes()` destruía el `<img>` y lo volvía a
   crear en cada tap del botón, así que la foto parpadeaba. Toca sólo la
   etiqueta del botón y el bloque `.mn-ext`. Si algún día se agrega otro
   elemento pesado a la ficha abierta, este es el patrón a seguir.
6. **La foto (`photo`) es opcional y vive sólo en la ficha ABIERTA.** El grid
   cerrado es la pantalla más cargada del programa: una grilla de fotos la
   volvería ilegible a hora pico, y como sólo algunos platos tienen foto,
   quedaría además despareja. Un plato sin `photo` se dibuja exactamente igual
   que antes. Las imágenes van a `assets/menu/<id>.jpg`, **4:3, 880 px de ancho,
   JPEG q≈0.68, ~40-120 KB cada una**. No se descargan hasta que alguien abre
   esa ficha, pero no por `loading="lazy"` —que se quitó, porque sólo agregaba
   un cuadro de demora— sino porque el `<img>` ni siquiera existe en el DOM
   mientras la ficha está cerrada. Pesan contra la cuota de
   Vercel como todo el árbol (§12): las siete del día 1 (cuatro principales +
   tres postres) son ~563 KB, y llevaron el repo de 2,9 a 3,4 MB. El
   2026-09-29 entraron cinco bandejas del buffet del día 3 (hojas, firmes,
   granos, proteína fría y cocida; faltan los hongos, que no salieron ese
   día), los cuatro principales y dos de los tres postres (falta el
   coulant): ~895 KB más entre las once. Después, los tres postres del
   día 2 (~163 KB), y del día 4 la alcachofa del buffet, tres principales
   y dos postres (~473 KB): 27 fotos y ~2 MB en total. Un ciclo
   completo con foto en todo —60 platos— serían unos 5 MB, casi el triple del
   repo: si se va para allá, decidir antes si las fotos siguen en el repo o
   pasan a un CDN.
   Sin ImageMagick ni Pillow en el entorno, el redimensionado se hace con el
   Chrome headless que ya se usa para los screenshots: un canvas con recorte
   "cover" + punto focal por foto y `toDataURL('image/jpeg', q)`. Es el mismo
   truco que el módulo Checklist usa en el teléfono del supervisor.
4. **El cruce se valida a máquina, no a ojo.** Ver §12.

### Receta 1c: Agregar un vino (con su botella)

Una entrada más en `WINES` con los campos de siempre (`identity`, `terroir`,
`winery`, `style`, `shortpitch`, `pitch`) y su overlay en `WINE_TRANS.en/.pt`.
Si falta un idioma, la ficha cae al español. Desde 2026-10-10 entra
automáticamente como chip en el Maridaje del editor de platos (§3.7).

**La botella (`bottle`) es opcional** y va **recortada al contorno**: WebP con
alfa en `assets/vinos/<id>.webp`, 720 px de alto, ~15 KB. Nunca una foto
cuadrada con fondo: la sombra la pone `drop-shadow` en CSS, que sigue la
silueta. Un vino sin `bottle` se dibuja exactamente como antes. El recorte se
hace con PIL + numpy fuera del repo (en el entorno de la sesión, no en el PC del
owner): fondo = lo conectado al borde de la foto y parecido a los colores claros
que dominan ese borde (puede haber más de uno), quedarse con la pieza que
contiene el centro de la botella (la costura entre dos fondos deja líneas
sueltas) y recortar la sombra del piso al ancho del cuerpo. La foto de origen
tiene que ser de estudio, sobre fondo claro y parejo; el blanco de la etiqueta
queda a salvo porque está rodeado de vidrio.

**Abrir un vino no redibuja la lista** (fix 2026-10-10). Con las botellas, el
`innerHTML` completo de `renderWines` recreaba las 17 `<img>` en cada tap y en
iOS todas parpadeaban en blanco al re-decodificarse, incluida la de la ficha
que se abría. Ahora `selectWine` parchea sólo la ficha que se cierra y la que se
abre (`wineExpandedHtml`), y `renderWines` reusa por clave cada ficha cuyo HTML
no cambió (caché `grid._fichas`, que guarda también las que un filtro ocultó).
Se verificó marcando cada `<img>` y comprobando que abrir, cerrar, buscar y
borrar la búsqueda no crean ninguna nueva. Es el mismo criterio que
`menuToggleGuion` en el Menú: **si la ficha tiene una imagen, no se rehace con
`innerHTML`**.

**Todas inclinadas 20°, cuello a la izquierda** (decisión del owner,
2026-10-10). Cada botella se ENDEREZA primero (eje largo de la silueta por PCA,
cuello arriba) y recién después se gira 20°: así la serie queda pareja aunque
las fotos lleguen derechas o torcidas en ángulos distintos. El borde se alisa
después del giro, trabajando a 3x (desenfoque + umbral) y reduciendo la máscara
por separado: las fotos con transparencia de paleta (casi binaria) traen
escalones que sin esto se ven en el teléfono. Desde ese día los 17 vinos de la
carta tienen botella (~25 KB cada una, ~435 KB en total); las fotos de origen
las mandó el owner y algunas venían a medio recortar (blanco opaco alrededor,
sombra de piso, marca de agua de Vivino sobre la base), todo resuelto en el
recorte.

### Receta 2: Agregar una familia de productos al E-Check

Por ejemplo, jugos del bar.

```js
// 1. Definir los datos (cerca de COCKTAILS o donde quieras):
const JUICES = [
  { id:'j1', name:'Jugo de naranja', group:'Frío' },
  { id:'j2', name:'Jugo verde',      group:'Frío' },
  { id:'j3', name:'Limonada de menta', group:'Frío' }
];

// 2. Registrar la fuente en COMANDA_SOURCES:
{ key:'juices', labelKey:'cmdSourceJuices', icon:'🥤',
  items: () => JUICES.map(j => ({
    sourceId: j.id, name: j.name, group: j.group, allergens: []
  })) }

// 3. Agregar la string en los 3 idiomas:
//    cmdSourceJuices: 'Jugos' / 'Juices' / 'Sucos'
```

Listo. Aparece un nuevo botón de categoría en el E-Check con los
jugos, mismo manejo de comensales, mismo agrupamiento por curso,
mismo drag-to-reorder.

### Receta 3: Agregar un módulo operativo nuevo en el header

Por ejemplo, un strip de "Eventos del día" arriba o abajo del staffing.

```js
// 1. STATE TOP — agregar:
const EVENTS_PATH = 'events';
let   EVENTS_DATA = null;

// 2. HTML — un nuevo container dentro de .ops-strip:
<div class="events-strip" id="events-strip"></div>

// 3. CSS — estilos del strip

// 4. JS — el módulo (en cualquier lugar abajo en el script):
async function eventsFetch() { /* REST GET */ }
function eventsRender()      { /* DOM write */ }
onI18nChange(eventsRender);

// 5. Boot — al final del script:
eventsFetch();
```

El módulo nuevo no toca ningún módulo existente. La regla i18n hook
y la regla STATE TOP garantizan que no se rompa nada.

---

## 8. Potencial latente (lo que el código ya soporta)

Sembré architecturalmente algunos features que NO están activos hoy
pero requieren poco trabajo para activarse:

**Integración con cocina/barra.** Cada item del E-Check carga un campo
`status` ('open' por ahora) que ya acepta 'sent' / 'served' /
'cancelled'. Y un campo `source` que dice si el item es de plato,
vino, coctel o custom — base para rooteo por estación de impresión.
Cuando llegue una impresora térmica al pase, los hooks ya están.

**Multi-mesero colaborativo.** El polling del E-Check sincroniza cada
8 segundos. Hoy es "uno mismo entre dispositivos"; con un campo
`waiter` agregado al schema y un PIN identitario, se vuelve "varios
meseros viendo las mismas mesas con sus propias responsabilidades".

**Cross-device del modo barista.** Hoy un solo barista por turno.
Estructura permite varios — el WebSocket listener de Firebase ya
distribuye eventos.

**Métricas operacionales.** El historial del café (`/orders_history`)
ya tiene `prepMs` por orden. El historial de mesas (`/comandas/{date}`
después de `closedAt`) tiene `openedAt`, `closedAt`, `timerStartedAt`,
duración por mesa. Tener un dashboard con: tiempo promedio de
preparación de café, mesas con duración anormal, postres más
solicitados, items más vendidos por servicio — todo eso es "leer los
buckets existentes y agregar".

**Voice notes / dictado en E-Check.** El campo `notes` del item es
string libre. Reemplazar el textarea por un botón de dictado del
navegador es una línea de Web Speech API.

**Modo offline.** La PWA (§2.1) ya sirve el shell desde cache cuando se
cae la red, pero solo para *leer*: un pedido que se tapea sin conexión se
pierde. Con una capa pequeña encima (queue de writes pendientes en
localStorage, drenada al volver online) se podría ingresar pedidos sin
red. El patrón de cola coalescente de §5 es la mitad del trabajo ya
hecha: falta que sobreviva a un reload.

---

## 9. Deuda intencional (qué NO está en producción real)

Hay decisiones conscientes de prototipo. Listarlas explícitas:

- **Tab CHECKLIST oculta desde 2026-11.** Su lugar en la tira lo tomó Experto
  (§3.8). Igual que Rol: se oculta el **acceso** — atributo `hidden` en
  `#tab-btn-checklist` —, no el módulo. Con ella queda sin acceso la guía de
  servicio del Quincho (§3.5); el owner eligió ocultarla del todo, sin puerta
  desde Experto. Revivirla = borrar el `hidden`.
- **Tab RECEPCIÓN oculta en producción desde 2026-10-10**, a pedido del owner,
  el mismo día que llegó a producción. Igual que Rol: se ocultó el **acceso**,
  no el módulo. La primera versión la apagó en todos lados; desde el 2026-10-19
  `RC_TAB_ON` se decide **por host** (como el Checklist en su momento): `true`
  sólo en el alias de staging (`explora-gastro-cycles-q2o3.vercel.app`) y en
  local, `false` en cualquier otro dominio. El botón nace con `hidden` (sin
  flash en prod) y el arranque se lo quita si `RC_TAB_ON`. Con `false` el
  arranque tampoco la reabre en el aparato que la dejó abierta (y le borra esa
  marca). Publicarla en producción = `RC_TAB_ON = true`. El contenido en
  Storage sigue publicado y detrás del gate.
- **Tab ROL oculta desde 2026-09-16.** No cumple función operativa: el turno
  activo ya se lee en el panel de staffing del header, así que el lector semanal
  duplicaba información sin agregar una decisión. Se ocultó el **acceso**, no el
  módulo — `rolEnter()`, el diccionario y `scripts/sync_rol.py` siguen intactos
  y el header sigue comiendo de `/staffing`. Revivirla = borrar el atributo
  `hidden` del botón, nada más. Efecto lateral buscado: con cinco tabs la tira
  se acorta y deja de cruzarse con la isla flotante del selector de idioma.
- **La sopa no entra al catálogo del Comande.** Con el buffet 2026 el almuerzo
  es autoservicio, así que la sopa la toma el viajero y nunca va en una comanda.
  Sólo afecta al almuerzo (`MENU_SOPAS` se mapea a `'Almuerzo'`); en cena ese
  lugar lo ocupa ENTRADA, con opciones reales.

- ~~**La app no pide credencial.**~~ **Saldado en 2026-09**: el gate de
  cuatro dígitos (§4.4) es la clave del salón que esta deuda pedía, una vez
  por dispositivo y sin fricción recurrente. Queda la deuda menor de que un
  PIN de cuatro dígitos es fuerza-brutable en teoría: la contención real es
  el rate-limiting de Firebase, no la longitud de la clave.
- **No hay sistema de usuarios.** PINs son strings hardcoded
  (555/666/999). Sin trazabilidad de quién hizo qué. La data tiene
  espacio para `waiter` pero no se llena.
- **Sin backups automáticos.** El export de Firebase es manual desde
  consola.
- ~~**Catálogos hardcoded en JS.**~~ **Saldado en buena parte el
  2026-10-10** (§3.7): platos, vinos, tragos y rótulos se editan desde la app.
  El catálogo *original* sigue en el script y agregar o borrar platos sigue
  siendo un commit.
- **No hay tests.** El programa se valida con uso real y commits
  reversibles. Para un solo desarrollador iterando rápido, el costo
  de tests automatizados todavía supera el beneficio.
- **CI implícito vía Vercel.** No hay GitHub Actions de build/test (las que
  existen son de datos: `sync-viajeros.yml`, `seed-viajeros.yml`, `sync-rol`).
  Vercel despliega cada push automáticamente — `main` a producción,
  `staging` a una URL fija para QA por iPhone, `feature/*` a previews
  efímeras. La separación de branches (sección 12) cubre la mayor parte
  de lo que harían tests automatizados en otro proyecto: el owner valida
  visualmente antes de aprobar el merge a `main`.

---

## 10. Anatomía del archivo

`index.html` es **el único archivo de programa** de la app (~7400 líneas
tras los módulos Checklist y Viajeros): todo el CSS, el markup y el JS
viven ahí. Lo acompañan, en la raíz, los tres archivos de la PWA
(`manifest.webmanifest`, `sw.js`, `favicon.svg` — ver §2.1) y `assets/`
con los íconos y `assets/fuentes/` (Objektiv para los menús impresos);
ninguno tiene lógica de la app. La excepción es `menus.html`, la imprenta de
menús (§3.10): una página aparte, autocontenida, enlazada desde la vista Menú.
Antes existía un duplicado `explora_atacama_app.V2.html`
como fuente de verdad mientras `index.html` quedaba como copia desplegada
— esa convención fue retirada el 2026-05-22 cuando la arquitectura de
branches (sección 12) reemplazó la necesidad de mantener dos versiones
locales en paralelo. Las "versiones paralelas" ahora viven en branches
de Git, no en archivos.

Mapa de regiones aproximadas (los rangos cambian a medida que crece;
úsalos como pista de búsqueda, no como verdad):

| Región | Aprox. líneas | Contenido |
|---|---|---|
| `<head>` | 1-15 | Title, fonts, Vercel analytics, Firebase SDK |
| CSS | 15-820 | Variables, layout, tipografía, animaciones, todos los módulos |
| HTML (body) | 820-985 | Header, tabs, containers de cada vista |
| `<script>` STATE TOP | 985-1170 | Todas las let/const accesibles desde boot |
| Diccionario `UI` | 1170-1610 | ES/EN/PT strings |
| Data estática | 1610-2400 | DISHES, WINES, COCKTAILS, MOCKTAILS, MOMENTOS, GUIONES |
| Cambio de menú 2026 | tras `DISHES` | `DIET_AXES`, `VJ_TAG_TO_AXIS`, `BUFFET_SLOTS`, `POSTRE_SLOTS`, `MENU_CYCLE_OFFSET`, `MENU_BUFFET`, `MENU_SOPAS`, `MENU_PRINCIPALES`, `MENU_POSTRES`, el bloque CENA 2026 (`MINIPLATO_SLOTS`, `CENA_PAN_SLOT`, `MENU_CENA_*`), `BAR_DISHES`, los `DISHES_LEGACY_*` (postres, principales de almuerzo y cena anteriores: retirados del catálogo pero reversibles con `DISHES.push(...)`) y el `DISHES.push` que unifica todo |
| Traducciones de contenido | tras `UI`, antes de los helpers | `DISH_TRANS` (EN/PT, **los 127 platos**: los 60 del ciclo original más los 67 del menú 2026 — buffet, sopas, principales, postres y carta de bar), `WINE_TRANS`, `GUION_TRANS` y los helpers `getDishTr`/`getWineTr`/`getGuionesTr`. Overlay por id, no campos por idioma — ver §5 |
| Vista Menú | tras `setTab` | `renderDishes` + `menuRender*` (almuerzo/cena/bar/búsqueda), `dietVerdict`, `menuHasMatrix`, `menuExclStrip`, `menuVerdicts`, `menuTile`, la lente (`menuToggleAxis`, `menuApplyRoom`) y `menuJumpTwin` |
| Navegación | 2200-2400 | setTab, setLang, openWineFromGuion |
| Render principal | 2400-2700 | renderDishes, renderWines, renderCocktails, etc. |
| Módulo Café | 2700-3700 | COFFEE_DATA + manual + modo servicio (waiter+barista+history) |
| Módulo Staffing | 3700-3800 | Fetch + render del roster |
| Módulo Desserts / 86 | 3800-3900 | Strip + form de postres/86 — **latente** desde 2026-06-22 (markup en `<template id="latent-postres-86">`, activadores JS comentados) |
| Módulo Wine tips | — | `winetips`: rota `WINE_TIPS` (68, trilingüe, estático) cada 15s en orden barajado; reemplazó a Postres/86. **Ya no vive en la ops-strip**: desde 2026-08-16 se aloja en el listado de platos vía park/place (`winetipsSlot`/`Park`/`Place`, §5), con casa oculta en `#winetips-home` |
| Módulo Clima (`wx`) | tras `winetips` | Ráfagas de la ventana de almuerzo + altitud, en una línea sobre las tabs. `wxUrl`/`wxPeakGust`/`wxFetch`/`wxRender` + cache `localStorage`. Open-Meteo, sin Firebase — ver §3.2 |
| Edición de la carta (`med`) | antes de `COFFEE MODULE DATA` (+ CSS tras `.mn-meta`, STATE TOP `MED_*`, UI `med*`) | Overlay de ediciones sobre platos/vinos/tragos/rótulos, editor en hoja inferior, fotos subidas. `medArrancar()` corre al final del script principal — ver §3.7 |
| Módulo Comandera | 3900-4200 | Gate + home + new + active + drag + history |
| Módulo Viajeros | ~5260-5525 (+ CSS ~1377, STATE TOP ~2500, UI ~2682) | Corcho de dietas por hab: stats/chips filtrantes, búsqueda con teclado numérico plegable, grilla con roster (primer nombre + bandera `VJ_NAC` en vez de esferas de iniciales), modal por hab. Read-only `/viajeros/current`. Notas del equipo (`vjNota*`) y fotos por viajero (`vjFoto*`, tras las notas: subida por arrastre/pegado/archivo, visor, purga en el cliente — §4.6) e importador de rostros desde el .zip de la oficina (`vjImp*`, sólo PC — §4.7) |
| Módulo Rol | 5500-6260 | PIN gate + lectura semanal del roster |
| Módulo Checklist | 6260-6940 | Sub-secciones + fases + carry-over + edit mode supervisor (acceso oculto desde 2026-11) |
| Módulo Experto | antes de `medArrancar()` (+ CSS al final del `<style>`, STATE TOP `EXP_*` tras Recepción) | `EXP_SEGS` (los puntos transcritos + tips), `expRender`/`expFaseHtml`/`expTipHtml`, parches en sitio (`expToggleChk`, `expPatchProgreso`), buscador `expIndexar`/`expIrPunto`. Ver §3.8 |
| Módulo Recepción | al final del script (+ CSS al final del `<style>`, STATE TOP tras Estudio, UI `rc*` sólo en `es`) | Guía de recepción: `rcCargarIndice` (Storage / `/recepcion-local/` + Cache API), `rcIndexar`/`rcBuscar`, vistas Inicio · Procedimiento · Referencia · Plantillas, visor de capturas. Ver §3.6 |
| Boot | dispersos | setLang(currentLang) + fetches iniciales |

Los módulos están agrupados, no entrelazados. Si vas a tocar el café,
todo lo del café está junto. Si vas a tocar la comandera, todo lo de
la comandera está junto.

---

## 11. Filosofía

Tres principios que guían las decisiones, escritos como reglas para
quienes contribuyan después:

**1 · La fricción de operación es enemiga.** Cada feature se mide por
cuántos taps cuesta usarla en plena hora pico. La velocidad importa
más que la elegancia del flujo. Un confirm() popup que cuesta un tap
extra es deuda — la app debe ser más rápida que una hoja de papel,
no más prolija.

**2 · El detalle, a mano.** El subtítulo del header es también la
norma de diseño: lo que importa está accesible, lo decorativo no se
nota. Ningún huésped debería ver la app — pero si la viera, leería
como un cuaderno cuidado, no como software corporativo.

**3 · Robustez por convención, no por framework.** Las reglas STATE
TOP, i18n hooks, optimistic UI y polling skip-on-interaction nacieron
de bugs reales. Cada una previene una clase de problema. Documentarlas
cuesta menos que el bug que viene después.

---

## 12. Workflow del repo

El programa se itera sobre un repo público en GitHub
(`fcodmonjes-cpu/Explora-GastroCycles`). La arquitectura de branches
separa **lo que está en uso**, **lo que está en revisión** y **lo que
está en exploración** — y cada una tiene su URL de Vercel distinta.

### Branches

| Branch | Rol | URL de Vercel |
|---|---|---|
| `main` | Producción. Lo que el staff del lodge usa en turno. | `gastrocycles.vercel.app` |
| `staging` | Cola de revisión. Lo que el owner mira desde iPhone antes de aprobar. | `gastrocycles-git-staging-<scope>.vercel.app` — **URL fija**, no cambia con cada commit |
| `feature/<nombre>` | Trabajo en curso de un feature nuevo. Iteraciones hasta que está listo para revisión. | Preview por commit, URL específica generada por Vercel |
| `fix/<nombre>` | Igual que feature, pero para correcciones puntuales. | Igual. |
| `master` | Legacy en sync con `main`. **No se usa** para trabajo nuevo. | — |

### Reglas

1. **Nunca commit ni push directo a `main`.** Solo recibe merges desde `staging`, y solo cuando el owner aprueba explícitamente. Un commit equivocado a main rompe la operación de un servicio en vivo.
2. **Trabajo nuevo siempre arranca en `feature/*` o `fix/*`.** Si voy a tocar cualquier cosa que no sea trivial, creo un branch.
3. **`staging` es el escenario de QA.** Cuando un feature está listo para que el owner lo vea desde iPhone, se mergea ahí — preferentemente fast-forward para mantener el historial lineal.
4. **El merge a `main` lo gatilla el owner.** Señales claras: "apruebo", "súbelo a producción", "mergea a main". Ambigüedad → preguntar.

### Flujo de una sesión de trabajo

**Al arrancar:**

1. `git status --short --branch` — confirmar dónde estoy. Si quedó algo a medias del día anterior, está acá.
2. Si estoy en `main` por error: salir antes de tocar nada. Crear/cambiar al branch correcto.
3. Releer las secciones de este archivo que toquen el área que voy a modificar.

**Trabajando:**

- Editar `index.html` directamente (no hay archivo paralelo desde 2026-05-22).
- Probar localmente con `py -m http.server 3000` y `http://localhost:3000/index.html`.
- Para módulos que tocan Firebase, considerar monkey-patch del `fetch` durante el desarrollo para no contaminar la base de producción con datos de prueba.

**Toolkit de validación local** (sin instalar dependencias — todo ya disponible en el entorno; sirve igual con cualquier modelo):

1. **Paridad de backticks:** `py -c "print(open('index.html',encoding='utf-8').read().count(chr(96))%2)"` → debe dar `0`. Un impar = template-literal sin cerrar = script halteado por TDZ (§5).
2. **Bytes NUL:** contar `b'\x00'` sobre el archivo en binario → debe dar `0` (la herramienta de edición a veces mete un NUL literal; ensucia el repo y rompe ripgrep).
3. **Syntax-check real con Node** (`node v24` está instalado): extraer los `<script>` inline (regex `/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi`) y `node --check` sobre el resultado. Atrapa errores de sintaxis sin ejecutar el DOM.
4. **Screenshot de render real con Chrome/Edge headless** (ambos instalados en `Program Files`): como los módulos viven detrás de una tab + Firebase, armar un *harness* que reuse el `<style>` real del `index.html` + markup estático que replique lo que emiten las funciones de render, y capturarlo: `chrome.exe --headless=new --disable-gpu --window-size=390,H --screenshot=out.png harness.html`. Atrapa errores de CSS/layout/overflow que el syntax-check no ve. **Caveat:** los emoji de bandera (indicadores regionales) **no renderizan en Windows** (salen como letras `BR`/`CL`); ese detalle solo se valida en iPhone.
5. **Scripts Python (`sync_*.py`):** correr con `PYTHONUTF8=1` en consola Windows — sin eso, los `print` con `≤`/`·`/`ñ` tiran `UnicodeEncodeError` (cp1252). En CI ubuntu corren sin el flag. Validar el pipeline con `--debug` (no escribe Firebase). Además, un **chequeo estático con `ast`** (funciones llamadas pero no definidas + constantes en mayúscula sin asignar) antes de gastar una corrida de CI: al editar bloques grandes es fácil borrar una función vecina y el `NameError` recién aparece a los 3 minutos, en el runner.
6. **Cruce de datos contra la fuente, a máquina.** Cuando entra contenido desde
   un documento del asesor (la matriz de restricciones son 9 ejes × 40 platos =
   360 celdas), no se revisa a ojo: un script lee la tabla del `.docx` con
   `zipfile` + regex sobre `word/document.xml`, extrae los arrays del
   `index.html` corriéndolos con `node -e`, cruza por nombre normalizado y
   reporta discrepancias. Debe dar **0**. El mismo script verifica que todo
   `'*'` tenga su `dietNotes`. Vive en el scratchpad de la sesión, no en el repo.
7. **Delta de Y bajo el dedo.** Para cualquier control que despliegue contenido
   variable, medir en el navegador que los elementos vecinos NO se mueven:
   `getBoundingClientRect().top + scrollY` antes y después de cada toggle. En la
   lente de restricciones (hoy latente, §3.1) se verificó en su momento que
   prender/apagar ejes dejaba los chips, la fila de acciones y la grilla
   exactamente donde estaban, y que el riel del selector de día mide 33 px
   tanto en almuerzo como en bar.
   **El caso más traicionero no es un toggle sino un dato que llega por red**,
   porque nadie lo está mirando cuando ocurre: el clima (§3.2) pinta después del
   primer paint y, sin alto reservado, empujaba `.main-tabs` 23 px hacia abajo —
   justo cuando el garzón va a tocarlas. Para esos módulos hay que recorrer
   *todos* los estados, no sólo el feliz: cargando · sin red · cada umbral · y
   el peor caso de largo del texto. El Y del vecino debe ser idéntico en todos.
8. **Screenshots y mediciones headless con viewport real.** `chrome
   --headless=new` en Windows tiene un **piso de ~512 px** de viewport: pedir
   `--window-size=390` renderiza a 512 y, peor, **las media queries de móvil no
   disparan** — se mide un layout que en el teléfono no existe. La vuelta: un
   wrapper con un `<iframe width="390">` apuntando a la página. El iframe evalúa
   sus propias media queries contra su ancho, así que adentro `innerWidth` vale
   390 de verdad. Para *leer* las mediciones desde el wrapper hace falta
   `--allow-file-access-from-files`; sin eso, `contentDocument` es opaco. El
   patrón que funciona: la página interna escribe el resultado en su
   `document.title`, el wrapper lo copia al suyo, y se lee con `--dump-dom`.
9. La **prueba real** sigue siendo cargar la página (server local o preview de Vercel) y, para lo que solo se ve en iOS, el QA del owner desde iPhone en la URL fija de staging.

**Al cerrar:**

| Estado | Acción |
|---|---|
| Listo para revisión | Commit en `feature/*` → push → merge a `staging` (fast-forward) → push staging. Reportar URL fija de staging al owner. |
| Incompleto pero quiero guardar | Commit en `feature/*` → push. Queda como WIP visible en el preview de Vercel, no toca staging. |
| Experimental o destructivo | Puede quedar uncommitted en working tree, o en un commit local sin push. |

### Hand-off entre sesiones

El estado del trabajo vive en **branches + commits**. Las decisiones de
diseño viven en **este archivo**. Las memorias persistentes del
asistente (`~/.claude/projects/.../memory/`) cubren preferencias del
owner y convenciones operacionales que no encajan en docs del repo.

Cuando el owner pida "retomemos lo de X":

1. `git log feature/X --oneline` — entender el camino recorrido.
2. `git diff main feature/X -- index.html` — ver el delta acumulado.
3. Abrir la URL del preview de Vercel para validar visualmente sin levantar local.

### Convenciones de código y contenido

- **Idioma de trabajo con el owner:** español.
- **Trilingüe (ES/EN/PT):** cualquier string visible al usuario debe existir en los 3 idiomas del diccionario `UI`. Si falta un idioma para un módulo nuevo, consultar al owner antes de traducir automáticamente.
- **Comentarios:** en español, salvo cuando se refieran a APIs/términos técnicos universales.
- **Paleta y tipografías:** Cormorant Garamond + Courier Prime, dark amber. No introducir colores nuevos sin avisar.
- **Convención de PINs:** 555 (mesero), 999 (barista), 9876 (supervisor Checklist). Gates desactivados el 2026-06-09 para reducir fricción: **Rol** (tenía 2098 — ahora entra directo; quedó "oculto" al final del strip scrollable y esa obscuridad reemplaza la clave) y **E-Check/comandera** (tenía 666 waiter / 777 recibidor — ahora entra directo como waiter; reimaginada como herramienta personal + intercom entre meseros). El código de ambos gates queda latente para reactivar en una línea (`ROL_PIN_CODE`/`rolRenderGate`/… y `COMANDA_PIN_CODE`/`COMANDA_RECIBIDOR_PIN`/`comandaRenderGate`/…). El módulo **Viajeros** (2026-07-17) nació sin gate por la misma lógica. Nuevos PINs deben ir aquí cuando se agreguen.

### El peso del repo es el peso de cada deployment

**La lección de 2026-09, que costó la cuota entera.** Vercel avisó 100 % de los
10 GB de Deployment Storage del plan Hobby. No era tráfico: **cada deployment
—main, staging y cada preview por commit— copia el árbol completo del repo, y
todos se acumulan contra el mismo total.** Había 278 MB de audios `.m4a` (las
grabaciones de las catas de menú) trackeados desde antes de que `.gitignore` los
cubriera. ~285 MB por deploy × ~35 deploys = 10 GB. Ninguno de esos archivos lo
servía la app.

La cuenta que conviene tener presente: **peso del árbol × deployments retenidos**.
Con el árbol en 2,7 MB, la misma cuota aguanta miles de deploys en vez de 35.

Dos barreras, no una:

- **`.gitignore`** — que no entre al repo.
- **`.vercelignore`** — que no entre al *deployment* aunque haya entrado al
  repo. Si mañana se cuela un audio o un Excel en un commit, la cuota no se
  mueve. Deja fuera también `scripts/` y `.git`, que el navegador nunca pide.

Cuando la cuota se llena, sacar los archivos sólo arregla los deploys futuros:
los viejos ya escritos siguen ocupando. Hay que borrarlos —
`npx vercel remove <proyecto> --safe` respeta los que tienen alias, así que
producción y la URL fija de staging quedan protegidas — y fijar
**Deployment Retention** de previews en el mínimo.

Material de trabajo (grabaciones, Excel, dossiers) **no va al repo**. Si hace
falta versionarlo, va a otro lado. Los archivos que se sacaron siguen en el
historial: `git show <commit>:"<archivo>"` los recupera.

### Lo que NO se hace

- No commitear a `main` sin aprobación.
- No introducir dependencias (npm, build tools, frameworks) sin discutirlo.
- No cambiar paleta o tipografías sin aviso.
- No traducir automáticamente — preguntar si falta un idioma.
- No borrar contenido de ATA Tools sin confirmar.
- No commitear secretos (tokens, credenciales) ni dejarlos en plain text en `.git/config`. Si se necesita autenticar, usar Windows Credential Manager.
- No commitear material de trabajo pesado (audios, Excel, PDFs de referencia): cada deployment de Vercel lo copia entero y suma contra la cuota.

### Excepciones válidas

Hotfix urgente (algo roto en plena hora de servicio): el flujo ideal
sigue siendo `fix/<nombre>` → staging → main, pero el owner puede
acelerar y pedir push directo a `main` si la urgencia lo amerita.
**Es la única excepción válida**, y siempre por solicitud explícita
del owner.

---

*Documento mantenido junto al código. Actualizar al agregar un
módulo nuevo o cambiar un patrón estructural.*
