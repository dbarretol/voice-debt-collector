# Diseño de la interfaz

Decisiones de diseño de la página. Cada cambio de la interfaz las sigue; si una deja de servir, se cambia aquí primero.

> **Estado:** aprobado el 2026-12-17, tras revisar un mockup de las tres pantallas, e implementado.

## Encargo

- **Qué es:** la demo de un agente de voz que cobra deudas de un banco ficticio, AnonyBank, en Perú y en soles.
- **Para quién:** alguien que ve la demo y quiere entender qué hace el agente, por ejemplo en una entrevista o en el portafolio. Quien presenta hace de deudor y habla con el agente.
- **Trabajo principal:** que se vea, mientras se habla, en qué punto de la cobranza va la llamada y cómo termina: acuerdo registrado, llamada programada o derivación a un asesor.

## Idea central: el expediente

Una cobranza real deja un expediente: los datos del deudor, la verificación, la deuda, la oferta y el resultado. La página es ese expediente, y se va llenando durante la llamada. Al terminar, el resultado queda como una **constancia sellada**, con el número de acuerdo y el monto. El sello es lo único llamativo de la página; todo lo demás es sobrio.

Se evita la estética de «app de IA»: nada de degradados, tarjetas idénticas con sombra, fondos crema o negros con un acento ácido.

## Color

| Nombre | Hex       | Uso                                                                                                                |
| ------ | --------- | ------------------------------------------------------------------------------------------------------------------ |
| Papel  | `#F3F5F7` | Fondo. Papel bond, frío, no crema                                                                                  |
| Hoja   | `#FFFFFF` | El expediente y la transcripción                                                                                   |
| Tinta  | `#1D2733` | Texto principal                                                                                                    |
| Lápiz  | `#5B6773` | Texto secundario, etiquetas, bordes activos                                                                        |
| Regla  | `#D5DBE1` | Bordes y separadores                                                                                               |
| Sello  | `#4A3B8F` | Acento único: botón de llamar, visualizador de voz y el sello final. Es el violeta de la tinta de sello de oficina |

Colores de estado, solo para el resultado y nunca de adorno:

| Nombre     | Hex       | Uso                                                   |
| ---------- | --------- | ----------------------------------------------------- |
| Acuerdo    | `#1E6B4E` | Acuerdo registrado, identidad verificada              |
| Aviso      | `#9A6512` | Pendiente de confirmar, llamada programada            |
| Derivación | `#A1372B` | Verificación fallida, derivación a un asesor, errores |

Todos los textos cumplen contraste AA sobre Papel y Hoja. Solo modo claro: el expediente es una hoja de papel y la demo se presenta en un solo modo. Se quita el selector de tema de la plantilla.

## Tipografía

- **IBM Plex Sans** para toda la interfaz. Es institucional, se lee bien en pantalla y tiene cifras tabulares.
- **IBM Plex Serif** solo para los montos y la constancia final, como en un documento bancario.
- Se quitan Public Sans y Commit Mono, de la plantilla.

| Paso         | Tamaño / interlineado  | Uso                       |
| ------------ | ---------------------- | ------------------------- |
| Monto grande | 40/44, Serif 600       | Deuda y monto del acuerdo |
| Título       | 24/32, Sans 600        | Nombre del deudor         |
| Sección      | 17/24, Sans 600        | Pasos del expediente      |
| Texto        | 16/24, Sans 400        | Transcripción y datos     |
| Detalle      | 14/20, Sans 400, Lápiz | Etiquetas y horas         |

- **Montos:** siempre con `font-variant-numeric: tabular-nums` y el formato `S/ 1,250.00`, con `Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN' })`.
- **Fechas:** en español: «viernes 18 de diciembre».
- **Mayúsculas:** se escribe en tipo oración, sin etiquetas en mayúsculas ni sobretítulos.

## Estructura

### Antes de la llamada: elegir el deudor

Una lista, no tarjetas: cada fila es un deudor ficticio, con nombre, deuda y días de mora. Elegir uno activa el botón, que dice a quién se llama. No se muestra el DNI.

```
 AnonyBank · Cobranzas (demo)

 Elija a quién llamar. Usted hará de deudor.

 ┌────────────────────────────────────────────────┐
 │ ○  Carlos Mendoza        S/ 850.00     15 días │
 │ ●  Ana Quispe          S/ 3,200.50     45 días │
 │ ○  Roberto Flores     S/ 12,750.00     90 días │
 │ ○  María Villanueva      S/ 450.75      7 días │
 │ ○  Jorge Castillo     S/ 28,000.00    180 días │
 └────────────────────────────────────────────────┘

 [ Llamar a Ana Quispe ]

 Todos los datos son ficticios. Se usa su micrófono.
```

### Durante la llamada: llamada a la izquierda, expediente a la derecha

```
 ┌──────────────────────────────┬─────────────────────────┐
 │ Ana Quispe        ▮▮▮ Hablando│ Expediente              │
 │                    00:42     │                         │
 │──────────────────────────────│ 1 Identidad  ✓ verificada│
 │ Agente   Buenas tardes, Ana… │ 2 Deuda      S/ 3,200.50│
 │ Usted    Tres, tres, siete…  │              45 días    │
 │ Agente   Gracias. Su deuda…  │ 3 Propuesta  3 cuotas de│
 │                              │              S/ 1,066.83│
 │                              │              pendiente  │
 │                              │ 4 Resultado  —          │
 │──────────────────────────────│                         │
 │ [🎤 Silenciar]     [ Colgar ] │                         │
 └──────────────────────────────┴─────────────────────────┘
```

- **Columna de la llamada:**
  - Arriba: nombre, estado del agente (Conectando, Escuchando, Pensando, Hablando) con el visualizador de barras pequeño, y la duración.
  - En medio: la transcripción como un acta, con «Agente» y «Usted» en una columna fija a la izquierda, sin burbujas de chat. Alineada a la izquierda.
  - Abajo: silenciar micrófono y colgar.
- **Expediente:** los pasos son una secuencia real, así que van numerados.
  - Cada paso muestra su dato cuando el agente lo obtiene.
  - Los pasos pendientes quedan en Lápiz.
  - Los cuatro pasos: Identidad, Deuda, Propuesta y Resultado.
- **En móvil:** una columna. El expediente queda arriba, plegado en una línea con el paso actual, y debajo la transcripción.

### Al terminar: la constancia

El paso Resultado se convierte en una constancia:

- **Contenido:** tipo de resultado, monto en Serif grande, fecha del primer pago y número de acuerdo.
- **Sello:** en violeta, rotado unos grados.
- **Si no hubo acuerdo:** con llamada programada, la constancia lleva la fecha y el motivo; con derivación, el motivo. El color sigue la tabla de estado.
- **Acción:** un botón «Llamar de nuevo».

## Movimiento

- **Visualizador de voz:** se mueve con la voz del agente.
- **Momento orquestado, uno solo:** el sello de la constancia, que cae y se asienta en unos 300 ms.
- **Pasos del expediente:** al completarse, hacen un fundido corto del dato nuevo. No hay entradas de secciones al cargar la página.
- **Con `prefers-reduced-motion`:** nada se anima; el sello aparece directamente.
- **Técnica:** solo se animan `transform` y `opacity`, con `ease-out`, nunca `ease-in`.

## Textos

- **Idioma y voz:** español, voz activa, en tipo oración. El idioma de la página es `lang="es"`.
- **Botones:** dicen lo que hacen y mantienen el nombre en todo el flujo: «Llamar a Ana Quispe», «Colgar», «Llamar de nuevo».
- **Errores:** dicen qué pasó y qué hacer, sin disculpas. Por ejemplo: «El agente no respondió. Compruebe en la terminal que está en marcha y vuelva a llamar.»
- **Sin marca de LiveKit en la cabecera:** se cita en el pie como tecnología usada.

## Accesibilidad

- `aria-label` en los botones que solo tienen icono.
- Foco visible en Sello, 2 px.
- La transcripción es una región `aria-live="polite"`.
- Los estados no dependen solo del color: llevan también icono y texto.

## Qué se cambió de la primera idea

La primera idea era el patrón de siempre: fondo oscuro, visualizador grande en el centro y burbujas de chat. Es lo mismo que haría para cualquier agente de voz. Se cambió por el expediente porque la cobranza tiene ese documento propio, y porque muestra lo que importa en la demo: en qué paso va la llamada, no solo que alguien habla.

## Decisiones tomadas

1. **El DNI de prueba** se documenta en el README, porque ya está en `data/seed.sql`, que es público. La página no lo recibe: solo remite al README.
2. **El deudor elegido** llega al agente como atributo `deudor_id` del participante, puesto por el endpoint del token. Sin él (consola, Playground), el agente usa `agent.demo_debtor_id`.
3. **El expediente** lo publica el agente como atributo `expediente` suyo, en JSON, tras cada herramienta. La página guarda el último, porque los atributos desaparecen cuando el agente sale de la sala.
4. **La transcripción** muestra con `#` los dígitos que dice el deudor antes de verificarse, como en el mockup.
5. **Constancias sin acuerdo:** la llamada programada lleva el sello en Aviso y la derivación en Derivación. Si se cuelga sin resultado, no hay sello.
6. **Errores:** se muestran en la pantalla de elegir deudor, no en avisos flotantes. Se quitó `sonner`.
