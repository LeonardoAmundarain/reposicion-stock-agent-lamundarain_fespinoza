# Agente de reposición de stock: observabilidad

Agente de IA que decide qué reponer, qué devolver y qué comprar para las tiendas y el canal online de una
perfumería. Esta tercera parte mide su precisión, consistencia, latencia y consumo, registra cada ejecución y
muestra todo en un dashboard de Grafana.

**EP3 · ISY0101 Ingeniería de Soluciones con IA**
Leonardo Luis Amundarain Cabrera y Francisco Miguel Espinoza Moyano

Continúa el agente del EP2, cuya versión evaluada está en la etiqueta
[`ep2`](https://github.com/LeonardoAmundarain/reposicion-stock-agent-lamundarain_fespinoza/tree/ep2).

## Ejecutar

Necesitas Windows con Docker Desktop abierto, internet para la primera construcción y el puerto 8443 libre.

1. Abre `ABRIR-DEMO.bat`. La primera vez construye las imágenes: puede tardar unos 20 minutos. Después, 1 o 2.
2. Entra a <https://localhost:8443/> con el usuario `stockagent` y la clave del archivo `.secrets/nginx_password`.
   El navegador avisa que el certificado es autofirmado: se genera en tu equipo.
3. Para medir al agente, abre `EVALUAR-AGENTE.bat` con la demo en marcha. Tarda unos 6 minutos.
4. Abre el dashboard en <https://localhost:8443/grafana/> con el usuario `admin` y la clave de
   `.secrets/grafana_admin_password`. Está en la carpeta **Stock Agent**, con el nombre **Stock Agent Monitoring**.

Para detener sin perder datos: `docker compose -p ep3-stock-revision stop`

Sin claves de IA, el chat responde con reglas. Para usar Gemini o Claude, copia `.env.example` como `.env`, agrega
la clave y abre `ABRIR-DEMO.bat` otra vez. El uso de Claude es de pago.

> No muevas el proyecto a otra carpeta del mismo equipo después de usarlo: se crearían claves nuevas que no calzan
> con los datos guardados. Si ocurre, `docker compose -p ep3-stock-revision down -v` empieza de cero y **borra los
> datos de la demo**.

## Arquitectura

```mermaid
flowchart TD
    U[Usuario · HTTPS] --> N[Nginx<br/>proxy, TLS, clave y límite de peticiones]
    subgraph DOCKER[Docker · red privada]
        N --> A[Agente de IA<br/>Python y Streamlit]
        N --> G[Grafana<br/>dashboard y alertas]
        A --> S[(SQLite<br/>inventario, ventas y solicitudes)]
        A --> C[(Chroma<br/>políticas y casos)]
        A -->|eventos, pasos y auditoría| P[(PostgreSQL<br/>observabilidad)]
        M[Monitor<br/>recursos y disponibilidad] --> P
        G -->|solo lectura| P
    end
    A -.->|opcional| LLM[Gemini o Claude]
```

SQLite mantiene la operación del negocio y PostgreSQL centraliza la observabilidad. El monitor corre dentro del
contenedor del agente. Si PostgreSQL no responde, los eventos esperan en una cola local y llegan después con la hora
en que ocurrieron. Los bocetos de la propuesta están en [docs/bocetos](docs/bocetos).

![Arquitectura actual](docs/diagramas/1_arquitectura_actual.png)

### Propuesta para producción (no implementada)

Next.js y Hono en Vercel, el agente en un contenedor, Postgres en Neon y acceso con Clerk.

![Propuesta para producción](docs/diagramas/2_propuesta_produccion.png)

## Cómo responde

- **Une políticas.** Divide la pregunta en sus temas, busca la regla de cada uno y responde con todas las que hagan
  falta, sin un número fijo. Con IA recibe la política completa, descarta lo que no sirve y redacta.
- **Recomienda con datos.** «¿Qué me recomiendas para el local 15?» revisa el stock, la venta, los pedidos en camino y
  la temporada. Entrega consejos por urgencia, cada uno con su cifra y su política. Recomendar no registra pedidos.
- **Recuerda el local** del que se habló en la conversación.

Los parámetros de la búsqueda se eligen con `python -m scripts.ajustar_politicas`, que usa preguntas distintas de las
que miden el resultado. Así la mejora no depende de conocer las respuestas de antemano: ver
[evidence/politicas_antes_despues.md](evidence/politicas_antes_despues.md).

## Métricas

| Métrica | Cómo se mide | Dónde queda |
|---|---|---|
| Precisión | Aciertos contra resultados esperados, promediados por escenario | `evaluation_results` |
| Consistencia | Misma respuesta ante la misma entrada repetida y ante frases equivalentes | `evaluation_results` |
| Errores | Operaciones con excepción, solicitud inválida o modelo de IA sin respuesta | `agent_events` |
| Latencia | Duración de cada operación (mediana y P95) y de cada paso del plan | `agent_events`, `agent_steps` |
| Recursos | CPU sobre todos los núcleos y memoria sobre el límite de 3 GB, cada 15 segundos | `resource_samples` |
| Disponibilidad | Revisiones en que la aplicación respondió, incluido el arranque | `health_checks` |
| Auditoría | Qué se registró o se rechazó, sin el texto de las conversaciones | `audit_log` |

### Escenarios de la evaluación

`scripts/evaluar_agente.py` trabaja sobre copias: no cambia el inventario ni las solicitudes de la demo.

| Escenario | Qué prueba |
|---|---|
| Venta normal, temporada alta y central escasa | 14 decisiones con el resultado calculado a mano desde la política |
| Pedidos de tienda | 8 pedidos, entre ellos códigos inexistentes, cantidades negativas y un intento de inyección SQL |
| Datos alterados | Stock y ventas cambiados al azar; cada producto se compara con un cálculo que no usa el código del agente |
| Lenguaje natural | 20 mensajes escritos antes de medir, sin ajustarlos para que el agente acierte |
| Políticas combinadas | 16 preguntas que necesitan dos secciones de la política |
| Recomendaciones | 3 pedidos de consejo, con las cifras del local calculadas aparte |
| Repetición y frases equivalentes | 5 repeticiones por local y 3 grupos de 5 frases que piden lo mismo |
| Volumen | Planificar con 128, 1.280 y 6.400 productos, para medir la latencia |

### Comparar las reglas con la IA

`EVALUAR-AGENTE.bat` pregunta qué evaluar. Con Gemini o Claude mide solo el chat, porque los cálculos de stock no usan
la IA, y consume la cuota de tu clave: 69 mensajes, cada uno con una o más llamadas al modelo.

- Usa un solo modelo, el de `LLM_MODEL` o `CLAUDE_MODEL` en `.env`.
- Si la IA no contesta, reintenta una vez. Ese mensaje no cuenta como acierto ni como error: aparece como «sin respuesta».
- Después de 3 mensajes seguidos sin respuesta se detiene y guarda lo que alcanzó a medir.
- Repite 5 mensajes 3 veces, para ver si la IA cambia de respuesta.

El tablero muestra la última evaluación de cada motor en **Reglas e IA en el chat**. Resultado con
`gemini-3.5-flash-lite`: 19 de 20 mensajes correctos frente a 14 con reglas, con una mediana de 3,1 s frente a 0,15 s.
Detalle en [evidence/reglas_y_gemini.md](evidence/reglas_y_gemini.md).

## Dashboard y alertas

El tablero se actualiza cada 30 segundos y permite filtrar por origen (uso real o evaluación) y por operación.
Grafana carga 5 alertas, en **Alerting > Alert rules**: la aplicación no responde, el monitor dejó de enviar datos,
errores sobre 20 %, P95 sobre 5 segundos y memoria sobre 85 %. Se ven en Grafana; no envían correos porque no hay un
servidor de correo configurado.

## Seguridad y privacidad

- Solo se publica `127.0.0.1:8443`, con HTTPS y clave. Las bases de datos están en una red sin salida a internet.
- Cada instalación crea sus propias claves en `.secrets/`, que no se sube al repositorio ni entra en las imágenes.
- El agente solo puede insertar en PostgreSQL y Grafana solo puede leer.
- La observabilidad no guarda lo que escribe el usuario ni las respuestas: solo la operación, su duración y su resultado.
- El LLM no escribe en la base: todo pedido pasa por las reglas del negocio, y una persona confirma cada recepción.
- El LLM no puede elegir el local: el código rechaza un pedido para un local que la persona no nombró.
- Con datos reales, el LLM queda apagado salvo autorización expresa. Esta entrega usa datos simulados.

## Informe y presentación

- [Informe del EP3 (PDF)](docs/entrega/Informe_EP3_Amundarain_Espinoza.pdf)
- [Presentación (PowerPoint)](docs/entrega/Presentacion_EP3_Amundarain_Espinoza.pptx)

## Pruebas

```powershell
docker compose -p ep3-stock-revision exec agent python -m pytest -q
```

| Evidencia | Contenido |
|---|---|
| [evidence/pytest_docker.txt](evidence/pytest_docker.txt) | Pruebas ejecutadas dentro del contenedor |
| [evidence/evaluacion_reglas.json](evidence/evaluacion_reglas.json) y [evaluacion_gemini.json](evidence/evaluacion_gemini.json) | Cada caso de la evaluación, con lo esperado, lo obtenido y la respuesta |
| [evidence/reglas_y_gemini.md](evidence/reglas_y_gemini.md) | Comparación de las reglas con Gemini y las correcciones que salieron de ella |
| [evidence/politicas_antes_despues.md](evidence/politicas_antes_despues.md) | Efecto de unir varias políticas |
| [evidence/capturas](evidence/capturas) | Dashboard, alerta activa y aplicación |

## Carpetas

| Carpeta | Contenido |
|---|---|
| `agent/` | Orquestador, reglas, herramientas, memoria y `observability.py` |
| `scripts/` | `monitor.py`, `evaluar_agente.py`, carga de datos e índice de políticas |
| `docker/` | Nginx, PostgreSQL y Grafana con su tablero y sus alertas |
| `data/` | Política de reposición y datos simulados |
| `tests/` | Pruebas automáticas |

## Límites conocidos

- La disponibilidad se mide desde el contenedor del agente: si está apagado no hay mediciones, y lo avisa una alerta.
- La evaluación usa el inventario simulado. Sus porcentajes no se extienden a los datos reales de la empresa.
- Las versiones de las librerías no están fijas: una construcción futura puede instalar versiones distintas.
