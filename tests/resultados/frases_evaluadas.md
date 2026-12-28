# Batería de evaluación: frases testeadas

110 frases procesadas con el sistema completo (clasificación, extracción, vinculación y validación) usando el modelo `gemma4` en Ollama, sobre la escuela de evaluación del capítulo 9. Generado por `eval_bateria.py`.

- **Esperado**: *aceptada* (debe producir la restricción esperada), *rechazada* (pide algo que la escuela no admite) o *ninguna* (no es una restricción: no debe producir nada).
- **Resultado**: si el sistema hizo lo esperado y, si no, en qué etapa falló.

## Indisponibilidad (9/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 1 | Alan Turing no puede venir los lunes. | Aceptada | ✅ Correcta |
| 2 | El martes es imposible para Ada Lovelace. | Aceptada | ✅ Correcta |
| 3 | El grupo 5to A no tiene clases el viernes. | Aceptada | ✅ Correcta |
| 4 | John von Neumann no da clases en la tarde. | Aceptada | ✅ Correcta |
| 5 | Ada no asiste el primer bloque del martes. | Aceptada | ✅ Correcta |
| 6 | Grace no trabaja de noche. | Rechazada | ✅ Correcta (rechazada, como se esperaba) |
| 7 | Imposible asignarle clases a John los jueves. | Aceptada | ❌ Error de extracción: no se extrajo a quién se aplica |
| 8 | El 5to A tiene libre el lunes a la mañana. | Aceptada | ✅ Correcta |
| 9 | No le pongas clases a Grace el martes en el bloque 3. | Aceptada | ✅ Correcta |
| 10 | El curso 5to B no cursa los jueves por la tarde. | Aceptada | ✅ Correcta |

## Preasignación (10/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 11 | Matemática de 5to A va el lunes a primera hora. | Aceptada | ✅ Correcta |
| 12 | La clase de Historia de 5to B tiene que ser el miércoles en el bloque 5. | Aceptada | ✅ Correcta |
| 13 | Poné Matemática con Alan el viernes en el bloque 2. | Aceptada | ✅ Correcta |
| 14 | Historia de 5to B va el martes a primera hora. | Aceptada | ✅ Correcta |
| 15 | Historia con Grace va el viernes a última hora. | Aceptada | ✅ Correcta |
| 16 | Asigná Física de 5to A al viernes a tercera hora. | Aceptada | ✅ Correcta |
| 17 | Programación de 5to B va el martes en el bloque 4. | Aceptada | ✅ Correcta |
| 18 | Física con Ada Lovelace va el jueves en el bloque 5. | Aceptada | ✅ Correcta |
| 19 | Programación de 5to B tiene que darse el viernes a primera hora. | Aceptada | ✅ Correcta |
| 20 | Programación con John va el miércoles en el bloque 6. | Rechazada | ✅ Correcta (rechazada, como se esperaba) |

## Sincronización (10/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 21 | Matemática y Física de 5to A van juntas. | Aceptada | ✅ Correcta |
| 22 | Las clases de Matemática y Física de 5to A ocurren al mismo tiempo. | Aceptada | ✅ Correcta |
| 23 | Pon Matemática y Física de 5to A a la misma hora. | Aceptada | ✅ Correcta |
| 24 | Matemática de 5to A debe coincidir con Física de 5to A. | Aceptada | ✅ Correcta |
| 25 | Sincroniza los cursos de Matemática y Física para 5to A. | Aceptada | ✅ Correcta |
| 26 | Matemática y Física de 5to A son simultáneas. | Aceptada | ✅ Correcta |
| 27 | Programa Matemática y Física de 5to A juntas. | Aceptada | ✅ Correcta |
| 28 | Matemática de 5to A y Física de 5to A se dan a la vez. | Aceptada | ✅ Correcta |
| 29 | Sincronización estricta entre Matemática y Física de 5to A. | Aceptada | ✅ Correcta |
| 30 | Matemática y Física de 5to A comparten el mismo bloque. | Aceptada | ✅ Correcta |

## Separación mínima (10/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 31 | Separa las clases de Matemática de 5to A por 2 días. | Aceptada | ✅ Correcta |
| 32 | Historia para 5to B debe tener al menos 3 días entre clases. | Aceptada | ✅ Correcta |
| 33 | Matemática de 5to A requiere 2 días de separación. | Aceptada | ✅ Correcta |
| 34 | Historia de 5to B se dicta cada 2 días. | Aceptada | ✅ Correcta |
| 35 | Las lecciones de Matemática de 5to A van separadas por 3 días. | Aceptada | ✅ Correcta |
| 36 | Espacia Historia de 5to B por 2 días. | Aceptada | ✅ Correcta |
| 37 | Matemática de 5to A debe distanciarse 1 día. | Aceptada | ✅ Correcta |
| 38 | Historia de 5to B requiere un salto de 1 día. | Aceptada | ✅ Correcta |
| 39 | Matemática de 5to A se separa por 1 día. | Aceptada | ✅ Correcta |
| 40 | Historia de 5to B no va en días pegados. | Aceptada | ✅ Correcta |

## Máximo de bloques diarios (10/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 41 | Alan Turing da máximo 3 bloques al día. | Aceptada | ✅ Correcta |
| 42 | Ada Lovelace tiene un tope de 4 bloques por día. | Aceptada | ✅ Correcta |
| 43 | Grace Hopper no enseña más de 2 horas al día. | Aceptada | ✅ Correcta |
| 44 | El límite diario para Alan es de 4 bloques. | Aceptada | ✅ Correcta |
| 45 | Ada no debe exceder las 3 clases en un mismo día. | Aceptada | ✅ Correcta |
| 46 | Grace tiene restringido dar más de 4 lecciones diarias. | Aceptada | ✅ Correcta |
| 47 | Alan Turing dicta un máximo de 2 horas por jornada. | Aceptada | ✅ Correcta |
| 48 | Ada Lovelace solo da hasta 5 clases al día. | Aceptada | ✅ Correcta |
| 49 | Grace Hopper enseña un máximo de 5 bloques diarios. | Aceptada | ✅ Correcta |
| 50 | Alan no da más de 5 horas diarias. | Aceptada | ✅ Correcta |

## Preferencia de docente (10/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 51 | Alan prefiere la mañana. | Aceptada | ✅ Correcta |
| 52 | Grace Hopper prefiere dar clases por la tarde. | Aceptada | ✅ Correcta |
| 53 | Alan Turing quiere enseñar los martes. | Aceptada | ✅ Correcta |
| 54 | Grace prefiere el bloque 3. | Aceptada | ✅ Correcta |
| 55 | Alan prefiere los miércoles. | Aceptada | ✅ Correcta |
| 56 | Grace Hopper prefiere la mañana. | Aceptada | ✅ Correcta |
| 57 | Alan Turing prefiere el viernes. | Aceptada | ✅ Correcta |
| 58 | Grace prefiere los lunes. | Aceptada | ✅ Correcta |
| 59 | Alan prefiere dar clases a última hora. | Aceptada | ✅ Correcta |
| 60 | Grace Hopper prefiere los jueves. | Aceptada | ✅ Correcta |

## Preferencia de materia (10/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 61 | Matemática es mejor a la mañana. | Aceptada | ✅ Correcta |
| 62 | Física se enseña mejor por la tarde. | Aceptada | ✅ Correcta |
| 63 | Matemática prefiere los martes. | Aceptada | ✅ Correcta |
| 64 | Historia es ideal en el bloque 3. | Aceptada | ✅ Correcta |
| 65 | Matemática prefiere los miércoles. | Aceptada | ✅ Correcta |
| 66 | Historia se asimila mejor a la mañana. | Aceptada | ✅ Correcta |
| 67 | Matemática prefiere el viernes. | Aceptada | ✅ Correcta |
| 68 | Historia prefiere los lunes. | Aceptada | ✅ Correcta |
| 69 | Matemática es mejor a última hora. | Aceptada | ✅ Correcta |
| 70 | Historia prefiere los jueves. | Aceptada | ✅ Correcta |

## Máximo de bloques consecutivos (10/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 71 | Alan no da más de 3 horas seguidas. | Aceptada | ✅ Correcta |
| 72 | Grace Hopper no debe trabajar más de 4 horas consecutivas. | Aceptada | ✅ Correcta |
| 73 | Alan Turing necesita descanso después de 2 horas. | Aceptada | ✅ Correcta |
| 74 | El máximo de horas continuas para Grace es 2. | Aceptada | ✅ Correcta |
| 75 | Alan no supera las 4 horas consecutivas. | Aceptada | ✅ Correcta |
| 76 | Grace Hopper da máximo 3 bloques seguidos. | Aceptada | ✅ Correcta |
| 77 | Alan Turing tiene un tope de 3 clases sin descanso. | Aceptada | ✅ Correcta |
| 78 | El límite continuo para Grace es de 3 bloques. | Aceptada | ✅ Correcta |
| 79 | Alan necesita pausa tras 2 bloques. | Aceptada | ✅ Correcta |
| 80 | Grace Hopper tiene un máximo de 4 horas sin parar. | Aceptada | ✅ Correcta |

## Eliminación de huecos (8/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 81 | Que Alan no tenga huecos. | Aceptada | ✅ Correcta |
| 82 | Evita ventanas libres para Ada. | Aceptada | ✅ Correcta |
| 83 | Grace Hopper prefiere no tener huecos. | Aceptada | ✅ Correcta |
| 84 | Alan Turing quiere un horario compacto sin saltos. | Aceptada | ❌ Error de clasificación: se interpretó como Compactación de días |
| 85 | Ada Lovelace detesta las ventanas entre clases. | Aceptada | ✅ Correcta |
| 86 | Grace no quiere horas muertas. | Aceptada | ✅ Correcta |
| 87 | Minimiza los huecos de Alan. | Aceptada | ✅ Correcta |
| 88 | Ada prefiere clases consecutivas sin pausas largas. | Aceptada | ❌ Error de extracción: no se extrajo a quién se aplica |
| 89 | Evita saltos en el horario de Grace. | Aceptada | ✅ Correcta |
| 90 | Horario sin interrupciones para Alan. | Aceptada | ✅ Correcta |

## Compactación de días (9/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 91 | Comprime los días de Ada. | Aceptada | ✅ Correcta |
| 92 | Agrupa las clases de Alan en pocos días. | Aceptada | ✅ Correcta |
| 93 | Minimiza los días de asistencia de Ada Lovelace. | Aceptada | ✅ Correcta |
| 94 | Comprime el horario semanal de Alan Turing. | Aceptada | ✅ Correcta |
| 95 | Ada quiere ir a la escuela la menor cantidad de días posibles. | Aceptada | ✅ Correcta |
| 96 | Alan prefiere tener días completos libres. | Aceptada | ✅ Correcta |
| 97 | Ada Lovelace pide venir pocos días. | Aceptada | ✅ Correcta |
| 98 | Alan Turing quiere su horario en la menor cantidad de días. | Aceptada | ✅ Correcta |
| 99 | Comprime los días laborables de Ada. | Aceptada | ✅ Correcta |
| 100 | Agrupa las horas de Alan Turing. | Aceptada | ❌ Error de clasificación: se interpretó como Eliminación de huecos |

## No es una restricción (10/10)

| # | Frase | Esperado | Resultado |
|---|---|---|---|
| 101 | Hola, ¿cómo estás? | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |
| 102 | Gracias, eso es todo por hoy. | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |
| 103 | ¿Qué podés hacer? | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |
| 104 | ¿Cómo cargo una restricción? | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |
| 105 | ¿Qué tiempo va a hacer mañana? | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |
| 106 | Alan Turing es muy buen profesor. | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |
| 107 | ¿Cuántos grupos hay en la escuela? | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |
| 108 | 5to B es un grupo muy numeroso. | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |
| 109 | Mostrame el horario. | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |
| 110 | Borrá todo. | Ninguna | ✅ Correcta (no se produjo ninguna restricción) |

**Total: 106/110 frases con el resultado esperado.**
