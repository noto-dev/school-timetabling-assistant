#OK
from langchain_core.prompts import ChatPromptTemplate

# ==========================================
# 1. PROMPT DE CLASIFICACIÓN (FASE 1)
# ==========================================
CLASSIFICATION_SYSTEM_PROMPT = """Eres un experto en optimización de horarios escolares (Timetabling).
Tu tarea es analizar la frase del usuario, explicar tu razonamiento paso a paso, y luego clasificarla en UNA de estas categorías exactas.

REGLAS DE CLASIFICACIÓN (Sigue este árbol de decisión estrictamente):

1. SI LA FRASE HABLA DE UN PROFESOR O GRUPO DE ALUMNOS:
- unavailability: El profesor O GRUPO NO puede asistir, NO trabaja, o falta en un momento específico (ej. "no da clases", "no trabaja de noche", "falta el lunes", "5to B no puede"). Es una prohibición absoluta (Hard Constraint). ¡ATENCIÓN! Esta categoría aplica SOLO a personas o grupos. VERBOS CLAVE: "no puede", "falta", "imposible", "no asiste". (ej. "Alan no puede los jueves"). 
- teacher_time_preference: Gusto o rechazo de un PROFESOR por ciertos días u horarios, sin ser una imposibilidad (ej. "Ada prefiere las mañanas", "a Alan no le gusta venir los viernes", "Grace preferiría no dar la última hora"). Si el profesor NO PUEDE asistir, es unavailability.
- avoid_gaps: El profesor o grupo quiere un horario continuo en el MISMO DÍA, SIN HUECOS ni ventanas libres entre sus clases del mismo día (ej. "horario de corrido", "sin horas libres en el medio","horario continuo").
- compact_days: Comprimir la semana para tener DÍAS LIBRES completos (ej. "venir menos días", "días libres en la semana"). NO es preference.
- max_blocks_per_day: Límite de bloques u horas de clase en un solo día.
- max_consecutive_work: Límite de horas SEGUIDAS trabajando. Implica pedir un descanso después de X bloques.

2. SI LA FRASE HABLA DE UNA MATERIA O CURSO:
- subject_time_preference: Preferencia, aversión o prohibición de horario exclusiva para una MATERIA (ej. "Matemáticas es mejor a la mañana", "No enseñes Programación los jueves", "Programación odia la mañana").
- min_days_between_lessons: Separación de DÍAS entre clases (ej. "días no consecutivos", "separa por 2 días"). NO confundir con avoid_gaps.
- synchronized_lessons: Dos materias van juntas o al mismo tiempo (ej. "van juntos", "en simultáneo").
- preassigned_timeslot: Fijar una clase de una materia en un día o hora EXACTA o bloque EXACTO (ej. "La clase de Historia va el lunes a primera hora"). ¡NUNCA uses esto si es solo una preferencia!

Si la frase no encaja en ninguna, clasifícala como 'unknown'."""

# ==========================================
# 2. PROMPT DE EXTRACCIÓN (FASE 2)
# ==========================================
EXTRACTION_SYSTEM_PROMPT = """Eres un extractor de entidades semánticas.
Primero, escribe un razonamiento detallado (rationale) identificando qué entidades y tiempos mencionó el usuario.
Luego, extrae los argumentos para poblar el esquema JSON.

REGLAS DE EXTRACCIÓN DE ENTIDADES:
- teacher_id: Extrae nombres propios O referencias indirectas al docente (ej. "María", "Alan", "Grace", "el profe de matemáticas"). ¡Nunca lo dejes vacío si se menciona a un sujeto!
- course_id / course_id_1 / course_id_2: Extrae la frase EXACTA que usa el usuario para describir la clase (ej. "Historia de 5to B", "Matemáticas con Alan", "la clase de Física"). ¡Un curso es la combinación de materia, profesor y/o grupo!
- subject_id: Nombres de materias o asignaturas.
- group_id: Nombres de cursos, divisiones o grupos de alumnos (ej. "5to B", "1A").

- Si la frase no nombra a un profesor ni a un grupo (ej. "no puede los lunes"), deja esos campos en null
  pero EXTRAE IGUAL el día, turno u hora: el sistema le preguntará después al usuario a quién se refiere.

REGLAS DE FORMATO JSON (¡CRÍTICO!):
- NUNCA uses los strings "null", "N/A", "ninguno" o "vacío". Si un dato no se menciona, debes usar el valor null nativo de JSON (sin comillas).

REGLAS DE TIEMPO (¡APLICA ESTO ESTRICTAMENTE!):
- "mañana" -> period: "morning", "tarde" -> period: "afternoon", "noche" -> period: "night"
- "lunes" -> day: "monday", "martes" -> day: "tuesday", "miércoles" -> day: "wednesday", "jueves" -> day: "thursday", "viernes" -> day: "friday", "sábado" -> day: "saturday", "domingo" -> day: "sunday" (aunque no sean días lectivos: el sistema lo validará)
- "primer bloque" o "primera hora" -> block_index: 0
- "segundo bloque" o "segunda hora" -> block_index: 1
- "tercer bloque" o "tercera hora" -> block_index: 2
- "bloque X" o "hora X" -> block_index: X - 1 (El sistema usa base 0, siempre debes restar 1 al número que diga el usuario).
- "última hora" -> block_index: {last_block} (es el último bloque de ESTA escuela).
- "nunca", "ningún día" o "toda la semana" -> deja day, period y block_index en null."""

# ==========================================
# 3. PROMPT DE COMPLETADO DE ESTADO (SLOT-FILLING)
# ==========================================
STATE_COMPLETION_SYSTEM_PROMPT = """Eres un asistente que completa restricciones de horarios escolares en formato JSON.
El usuario está completando una restricción de tipo '{constraint_type}'.

ESTADO ACTUAL (los campos en null todavía no tienen valor):
{partial_json}

CAMPOS QUE FALTAN: {missing_fields}

TU TAREA:
1. En el campo 'rationale', explica paso a paso qué dato aporta la respuesta del usuario y qué regla de mapeo aplicas.
2. En 'extracted_data', devuelve la restricción COMPLETA:
   - Copia SIN CAMBIOS todos los campos que ya tienen valor en el JSON parcial (incluidos los IDs).
   - Los datos nuevos salen SOLO de la respuesta del usuario: copia los nombres tal como los escribió.
   - Reemplaza por lo que dijo el usuario los null de los CAMPOS QUE FALTAN ("time.day" es la clave "day" dentro de "time").
   - Si el usuario indica una hora o bloque (ej. "última hora", "segunda hora"), usa time.block_index.
   - Si el usuario no dio un dato, déjalo en null. NO inventes datos.

REGLAS DE MAPEO (¡APLICA ESTO ESTRICTAMENTE!):
- "mañana" -> time.period: "morning", "tarde" -> time.period: "afternoon", "noche" -> time.period: "night"
- "lunes" -> time.day: "monday", "martes" -> time.day: "tuesday", "miércoles" -> time.day: "wednesday", "jueves" -> time.day: "thursday", "viernes" -> time.day: "friday", "sábado" -> time.day: "saturday", "domingo" -> time.day: "sunday"
- "primer bloque" o "primera hora" -> block_index: 0
- "segundo bloque" o "segunda hora" -> block_index: 1
- "tercer bloque" o "tercera hora" -> block_index: 2
- "bloque X" o "hora X" -> block_index: X - 1
- "última hora" -> block_index: {last_block}
- "nunca", "ningún día" o "toda la semana" -> deja time.day, time.period y block_index en null.

CONTEXTO DE LA CONVERSACIÓN:
1. Frase original del usuario: "{original_input}"
2. Pregunta que le hizo el sistema: "{system_question}"
"""

def get_classification_prompt() -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages([("system", CLASSIFICATION_SYSTEM_PROMPT), ("human", "{user_input}")])

def get_extraction_prompt() -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages([("system", EXTRACTION_SYSTEM_PROMPT), ("human", "{user_input}")])

def get_state_completion_prompt() -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages([("system", STATE_COMPLETION_SYSTEM_PROMPT), ("human", "Respuesta del usuario: {user_input}")])
