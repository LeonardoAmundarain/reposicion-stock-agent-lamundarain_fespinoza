# Unir varias políticas: antes y después

Modo de reglas, sin IA. Cada pregunta necesita dos secciones de `data/politicas.md`, y cada sección citada suma un
acierto. Ambas versiones se midieron el 2 de diciembre de 2026 con el mismo evaluador.

| Preguntas | Antes: una política por respuesta | Después: las necesarias |
|---|---|---|
| Primera tanda (8) | 6 de 16 | 9 de 16 |
| Segunda tanda (8), escrita antes de mejorar la búsqueda y sin usarla para ajustar | 5 de 16 | 9 de 16 |
| **Total** | **11 de 32 (34 %)** | **18 de 32 (56 %)** |

Los parámetros se eligieron con otras 143 preguntas: las 17 de `scripts/eval_embeddings.py`, solas y unidas de a dos.

## Qué se probó y no se usó

| Idea | Resultado en las preguntas de ajuste |
|---|---|
| Comparar también las palabras en común | No mejora el equilibrio entre políticas encontradas y políticas que sobran |
| Incluir las políticas apenas más lejanas | Encuentra más, pero casi la mitad de lo citado sobra |

## Límite

En 14 de las 16 preguntas el agente cita una de las dos políticas y en 2 cita ambas. La búsqueda depende del modelo de
embeddings, que es pequeño y local.
