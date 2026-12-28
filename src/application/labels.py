# OK
# Etiquetas legibles para los mensajes que ve el usuario.
# Traducen nombres internos  a texto en español, para no exponer detalles de implementación.
from typing import List, Optional

from src.application.state import KnowledgeBase
from src.domain.entities import DayOfWeek, TimePeriod

DAY_LABELS = {
    DayOfWeek.MONDAY: "lunes",
    DayOfWeek.TUESDAY: "martes",
    DayOfWeek.WEDNESDAY: "miércoles",
    DayOfWeek.THURSDAY: "jueves",
    DayOfWeek.FRIDAY: "viernes",
    DayOfWeek.SATURDAY: "sábado",
    DayOfWeek.SUNDAY: "domingo",
}

PERIOD_LABELS = {
    TimePeriod.MORNING: "mañana",
    TimePeriod.AFTERNOON: "tarde",
    TimePeriod.NIGHT: "noche",
}

FIELD_LABELS = {
    "teacher_id": "el profesor",
    "group_id": "el grupo",
    "subject_id": "la materia",
    "course_id": "el curso (materia y grupo)",
    "course_id_1": "el primer curso (materia y grupo)",
    "course_id_2": "el segundo curso (materia y grupo)",
    "time": "el día u horario",
    "time.day": "el día",
    "time.period": "el turno (mañana o tarde)",
    "time.block_index": "la hora o bloque",
    "day": "el día",
    "block_index": "la hora o bloque",
    "min_days": "la cantidad mínima de días entre clases",
    "max_blocks": "la cantidad máxima de horas por día",
    "max_consecutive_blocks": "la cantidad máxima de horas seguidas",
    "preference": "si ese horario se prefiere o se evita",
    "weight": "la prioridad (de 1 a 5)",
}

def day_label(day: DayOfWeek) -> str:
    """Devuelve el nombre del día en español (ej. 'lunes')."""
    return DAY_LABELS.get(day, day.value)

def period_label(period: TimePeriod) -> str:
    """Devuelve el nombre del turno en español (ej. 'mañana')."""
    return PERIOD_LABELS.get(period, period.value)

def field_label(field: str) -> str:
    """Devuelve la descripción legible de un campo (ej. 'teacher_id' -> 'el profesor')."""
    return FIELD_LABELS.get(field, field.replace("_", " ").replace(".", " "))

def join_labels(labels: List[str], conjunction: str) -> str:
    """Une etiquetas en una frase natural: 'a', 'a y b', 'a, b y c'."""
    if len(labels) <= 1:
        return "".join(labels)
    return f"{', '.join(labels[:-1])} {conjunction} {labels[-1]}"


def describe_missing_fields(fields: List[str], alternatives: bool = False) -> str:
    """
    Describe los campos que faltan para el usuario.
    alternatives=True indica que basta con UNO de ellos
    (ej. 'el profesor o el grupo'); en otro caso se necesitan todos
    (ej. 'el día y la hora o bloque').
    """
    return join_labels([field_label(f) for f in fields], "o" if alternatives else "y")

def teacher_name(kb: KnowledgeBase, teacher_id: Optional[str]) -> str:
    """Nombre del docente a partir de su ID (o el ID si no se encuentra)."""
    return next((t.name for t in kb.teachers if t.id == teacher_id), str(teacher_id))

def subject_name(kb: KnowledgeBase, subject_id: Optional[str]) -> str:
    """Nombre de la materia a partir de su ID (o el ID si no se encuentra)."""
    return next((s.name for s in kb.subjects if s.id == subject_id), str(subject_id))

def course_name(kb: KnowledgeBase, course_id: Optional[str]) -> str:
    """Descripción del curso: 'Materia de Grupo' (o el ID si no se encuentra)."""
    course = next((c for c in kb.courses if c.id == course_id), None)
    if course is None:
        return str(course_id)
    group = next((g.name for g in kb.groups if g.id == course.group_id), course.group_id)
    return f"{subject_name(kb, course.subject_id)} de {group}"

# Nombres breves de los campos ajustables, para informar qué cambió al reemplazar una restricción
CHANGE_LABELS = {
    "weight": "prioridad",
    "preference": "preferencia",
    "max_blocks": "máximo de horas por día",
    "max_consecutive_blocks": "máximo de horas seguidas",
    "min_days": "días mínimos entre clases",
}

# Valores de la preferencia en español
PREFERENCE_LABELS = {"prefer": "preferir", "avoid": "evitar"}

def describe_changes(old, new) -> str:
    """
    Describe en qué cambió una restricción reemplazada por otra.
    """
    old_data, new_data = old.model_dump(), new.model_dump()
    changes = []
    for field, label in CHANGE_LABELS.items():
        if field in old_data and old_data.get(field) != new_data.get(field):
            before, after = old_data[field], new_data[field]
            if field == "preference":
                before, after = PREFERENCE_LABELS.get(before, before), PREFERENCE_LABELS.get(after, after)
            changes.append(f"{label}: {before} → {after}")
    return ", ".join(changes) or "se reemplazó la anterior"


def group_name(kb: KnowledgeBase, group_id: Optional[str]) -> str:
    """Nombre del grupo a partir de su ID (o el ID si no se encuentra)."""
    return next((g.name for g in kb.groups if g.id == group_id), str(group_id))


def describe_time(time) -> str:
    """
    Describe un selector de tiempo: 'lunes, mañana', 'martes, bloque 1', 'todos los días'.
    Los bloques se muestran desde 1, como los nombra el usuario.
    """
    parts = [day_label(time.day) if time.day else "todos los días"]
    if time.block_index is not None:
        parts.append(f"bloque {time.block_index + 1}")
    elif time.period is not None:
        parts.append(period_label(time.period))
    return ", ".join(parts)


# Nombre en español de cada tipo de restricción
CONSTRAINT_LABELS = {
    "unavailability": "Indisponibilidad",
    "min_days_between_lessons": "Separación mínima entre clases",
    "max_blocks_per_day": "Máximo de horas por día",
    "synchronized_lessons": "Clases simultáneas",
    "preassigned_timeslot": "Clase en horario fijo",
    "avoid_gaps": "Evitar horas libres",
    "compact_days": "Concentrar en pocos días",
    "teacher_time_preference": "Preferencia horaria del profesor",
    "subject_time_preference": "Preferencia horaria de la materia",
    "max_consecutive_work": "Máximo de horas seguidas",
}


def describe_constraint(constraint, kb: KnowledgeBase) -> str:
    """
    Describe una restricción en español con los nombres de la escuela, para mostrarla al
    usuario (en /state y en el núcleo de conflicto). Ejemplo:
    "Indisponibilidad: Alan Turing, lunes, mañana".
    """
    data = constraint.model_dump()
    label = CONSTRAINT_LABELS.get(constraint.type, constraint.type)

    # Sujeto: profesor y/o grupo, o materia, o curso(s)
    subjects = []
    if data.get("teacher_id"):
        subjects.append(teacher_name(kb, data["teacher_id"]))
    if data.get("group_id"):
        subjects.append(group_name(kb, data["group_id"]))
    if data.get("subject_id"):
        subjects.append(subject_name(kb, data["subject_id"]))
    if data.get("course_id"):
        subjects.append(course_name(kb, data["course_id"]))
    if data.get("course_id_1") and data.get("course_id_2"):
        subjects.append(f"{course_name(kb, data['course_id_1'])} y {course_name(kb, data['course_id_2'])}")

    # Detalle propio de cada tipo
    details = []
    if getattr(constraint, "time", None) is not None:
        details.append(describe_time(constraint.time))
    if data.get("preference"):
        details.append("preferir" if data["preference"] == "prefer" else "evitar")
    if constraint.type == "preassigned_timeslot":
        details.append(f"{day_label(constraint.day)}, bloque {constraint.block_index + 1}")
    if data.get("min_days") is not None:
        details.append(f"al menos {data['min_days']} días")
    if data.get("max_blocks") is not None:
        details.append(f"máximo {data['max_blocks']}")
    if data.get("max_consecutive_blocks") is not None:
        details.append(f"máximo {data['max_consecutive_blocks']} seguidas")

    return f"{label}: {', '.join(subjects + details)}"
