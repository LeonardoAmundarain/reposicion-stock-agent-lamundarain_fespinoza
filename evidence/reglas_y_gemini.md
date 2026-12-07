# Reglas y Gemini en el chat

Medido el 2 de diciembre de 2026 en Docker, con el mismo evaluador y el inventario simulado. Modelo:
`gemini-3.5-flash-lite`. Los modelos principales de Gemini estaban saturados ese día (HTTP 503 o sin respuesta).

| Medición | Reglas | Gemini, primera versión | Gemini, versión corregida |
|---|---|---|---|
| Mensajes correctos | 14 de 20 | 19 de 20 | 19 de 20 |
| Políticas necesarias citadas | 18 de 32 | 22 de 32 | **27 de 32** |
| Cifras correctas en los consejos | 5 de 5 | 5 de 5 | 5 de 5 |
| Frases equivalentes | 13 de 15 | 15 de 15 | 15 de 15 |
| Mismo mensaje repetido | No se mide | 14 de 15 | 15 de 15 |
| Latencia mediana | 0,15 s | 3,0 s | 3,1 s |
| Latencia P95 | 0,9 s | 5,6 s | 4,9 s |
| Tokens por conversación | 0 | 3.069 | 3.423 |

## Qué se encontró al leer las respuestas

El puntaje de la primera versión era bueno, pero había dos problemas que casi no mostraba:

1. **Registraba pedidos en un local que nadie indicó.** «Haz el pedido de hoy» creó solicitudes en los tres locales.
2. **Respondía mal cuando el buscador no le entregaba la regla.** Dijo que las cotizaciones sirven para decidir la compra
   y que la política no indica el plazo de llegada.

## Qué se corrigió

- El código rechaza un pedido si la persona no nombró ese local. No depende de que el modelo obedezca la instrucción.
- La IA recibe la política completa, que son 28 reglas, con lo más cercano a la pregunta primero.

## Preguntas de control

Se escribieron después de la primera evaluación y antes de corregir, y no forman parte de ella.

| Control | Antes | Después |
|---|---|---|
| Políticas necesarias citadas, en 8 preguntas | 8 de 11 | 11 de 11 |
| Mensajes sin local que registraron un pedido | 4 de 4 | **0 de 4** |

## Límites

- Es un solo modelo, en un solo día y con 69 mensajes. Otro modelo puede dar otro resultado.
- El mensaje que figura como error, «planifica la reposición», sí preguntó el local. El evaluador lo marca porque el agente
  consultó recomendaciones antes de preguntar.
- El nivel gratuito limita las peticiones: en la primera evaluación hubo 3 rechazos por cuota, resueltos al reintentar.
- Con Gemini, los mensajes y los datos consultados salen hacia Google. Esta medición usa datos simulados.
