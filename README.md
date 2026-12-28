# School Timetabling Assistant

Asistente para armar horarios escolares.

El usuario escribe sus condiciones en lenguaje natural (por ejemplo, «Ada no puede los lunes») y el sistema genera un horario que las respeta. Combina dos partes:

- **Un modelo de lenguaje local** (gemma4, con Ollama), que traduce cada frase a una restricción estructurada.
- **Un solver matemático** (OR-Tools CP-SAT), que calcula el horario o indica qué restricciones se contradicen.

![Demostración del asistente](docs/demo.gif)

[Ver el video completo](docs/demo.mp4)

## Requisitos

- Python 3.12 o superior
- [uv](https://docs.astral.sh/uv/)
- [Ollama](https://ollama.com/)

## Instalación

Desde la carpeta del proyecto:

```
uv sync
ollama pull gemma4
```

## Uso

Con Ollama en ejecución:

```
uv run main.py
```

Se pueden escribir frases como estas:

- «Ada no puede los lunes»
- «Alan Turing prefiere dar clases por la mañana»
- «Evita que Ada tenga huecos en su horario»

Si falta un dato o un nombre es ambiguo, el asistente lo pregunta.

### Comandos

| Comando | Qué hace |
|---|---|
| `/solve` | Genera el horario |
| `/schedule` | Muestra el último horario |
| `/state` | Muestra las restricciones guardadas |
| `/entities` | Muestra docentes, materias y cursos |
| `/delete` | Elimina una restricción |
| `/clear` | Borra todas las restricciones |
| `/debug` | Activa o desactiva el modo de depuración |
| `/help` | Muestra la ayuda |
| `/exit` | Guarda y sale |

Los datos de la escuela y las restricciones se guardan en `data/system_state.json`.

## Estructura

```
src/domain/          entidades y restricciones
src/application/     flujo de la conversación, vinculación de nombres y validación
src/infrastructure/  modelo de lenguaje, solver, interfaz y guardado
tests/               evaluación con 110 frases
data/                datos de la escuela
```

## Evaluación

La batería de 110 frases mide si el sistema interpreta bien cada pedido:

```
uv run tests/eval_bateria.py
```

En la última ejecución registrada con gemma4, 106 de las 110 frases dieron el resultado esperado. El detalle está en [tests/resultados/frases_evaluadas.md](tests/resultados/frases_evaluadas.md).
