from typing import Literal, Optional, Annotated, Union
from pydantic import BaseModel, ConfigDict, Field
from src.domain.entities import (
    TeacherId, SubjectId, StudentGroupId, CourseId, LessonId, 
    DayOfWeek, TimePeriod
)

class TimeSelector(BaseModel):
    """Permite seleccionar conjuntos de bloques de tiempo."""
    model_config = ConfigDict(frozen=True)
    
    day: Optional[DayOfWeek] = Field(
        default=None, 
        description="Día de la semana. MAPEO ESTRICTO: 'lunes'->'monday', 'martes'->'tuesday', 'miércoles'->'wednesday', 'jueves'->'thursday', 'viernes'->'friday'."
    )
    period: Optional[TimePeriod] = Field(
        default=None, 
        description="Turno del día. MAPEO ESTRICTO: 'mañana'->'morning', 'tarde'->'afternoon', 'noche'->'night'."
    )
    block_index: Optional[int] = Field(
        default=None, 
        ge=0, 
        description="Índice numérico del bloque. MAPEO ESTRICTO: 'primera hora'->0, 'segunda hora'->1, 'tercera hora'->2, 'última hora'->el último bloque del día (según las reglas del prompt). Si dice 'bloque X', usa X-1."
    )

# HARD CONSTRAINTS

class UnavailabilityConstraint(BaseModel):
    """Un profesor o grupo no está disponible en un tiempo específico."""
    model_config = ConfigDict(frozen=True)
    type: Literal["unavailability"] = "unavailability"

    teacher_id: Optional[TeacherId] = Field(
        default=None, 
        description="Nombre propio o referencia al profesor que NO puede asistir (ej. 'juan', 'Alan', 'Grace', 'el profe de matemáticas')."
    )
    group_id: Optional[StudentGroupId] = Field(
        default=None, 
        description="Nombre del grupo o curso de alumnos que NO está disponible (ej. '6to B', '1° 3°)."
    )

    time: TimeSelector = Field(
        description="El momento temporal exacto en el que ocurre la indisponibilidad."
    )


class MinDaysBetweenLessonsConstraint(BaseModel):
    """Fuerza a que las lecciones de un curso se distribuyan en la semana."""
    model_config = ConfigDict(frozen=True)
    type: Literal["min_days_between_lessons"] = "min_days_between_lessons"    
    
    course_id: CourseId = Field(
        description="Frase EXACTA del usuario que describe la clase, combinando materia, grupo y/o profesor (ej. 'Programación de 5to B', 'Matemáticas con Alan'). ¡No lo separes!"
    )
    min_days: int = Field(
        ge=1, 
        description="Cantidad mínima de días enteros que deben separar a las clases de esta materia."
    )


class MaxBlocksPerDayConstraint(BaseModel):
    """Evita la sobrecarga diaria limitando los bloques de tiempo ocupados (LimitBusyTimesConstraint)."""
    model_config = ConfigDict(frozen=True)
    type: Literal["max_blocks_per_day"] = "max_blocks_per_day"
    
    teacher_id: Optional[TeacherId] = Field(
        default=None, 
        description="Nombre del profesor al que se le aplica el límite diario."
    )
    group_id: Optional[StudentGroupId] = Field(
        default=None, 
        description="Nombre del grupo de alumnos al que se le aplica el límite diario."
    )
    max_blocks: int = Field(
        ge=1, 
        description="Número máximo de bloques u horas permitidas en un solo día."
    )


class SynchronizedLessonsConstraint(BaseModel):
    """Dos cursos deben ocurrir exactamente al mismo tiempo."""
    model_config = ConfigDict(frozen=True)
    type: Literal["synchronized_lessons"] = "synchronized_lessons"

    course_id_1: CourseId = Field(
        description="Frase EXACTA que describe el primer curso a sincronizar (ej. 'Física de 1A')."
    )

    course_id_2: CourseId = Field(
        description="Frase EXACTA que describe el segundo curso a sincronizar (ej. 'Química de 1B')."
    )


class PreassignedTimeslotConstraint(BaseModel):
    """Fija una clase de un curso específico a un día y bloque exacto (Fijación Absoluta)."""
    model_config = ConfigDict(frozen=True)
    type: Literal["preassigned_timeslot"] = "preassigned_timeslot"
    
    course_id: CourseId = Field(
        description="Nombre de la materia y el grupo que se desea fijar (ej. 'Matemáticas de 5to A')."
    )
    day: DayOfWeek = Field(
        description="Día exacto de la semana en el que debe ocurrir la clase."
    )
    block_index: int = Field(
        ge=0, 
        description="Índice del bloque exacto (0-indexado) en el que debe iniciar la clase."
    )


# SOFT CONSTRAINTS

class AvoidGapsConstraint(BaseModel):
    """Minimiza los huecos (ventanas) en el horario."""
    model_config = ConfigDict(frozen=True)
    type: Literal["avoid_gaps"] = "avoid_gaps"
    
    teacher_id: Optional[TeacherId] = Field(
        default=None, 
        description="Nombre del profesor que desea evitar huecos u horas libres."
    )
    group_id: Optional[StudentGroupId] = Field(
        default=None, 
        description="Nombre del grupo de alumnos que desea un horario continuo."
    )
    weight: int = Field(
        default=1, ge=1,  le=5,
        description="Nivel de prioridad o peso de esta preferencia  (1 a 5)."
    )

class CompactDaysConstraint(BaseModel):
    """Minimiza la cantidad de días de asistencia."""
    model_config = ConfigDict(frozen=True)
    type: Literal["compact_days"] = "compact_days"
    
    teacher_id: TeacherId = Field(
        description="Nombre del profesor que desea comprimir su horario en menos días."
    )
    weight: int = Field(
        default=1, ge=1,  le=5,
        description="Nivel de prioridad de esta preferencia (1 a 5)."
    )

class TeacherTimePreferenceConstraint(BaseModel):
    """Preferencia de un profesor por enseñar (o evitar) ciertos horarios."""
    model_config = ConfigDict(frozen=True)
    type: Literal["teacher_time_preference"] = "teacher_time_preference"
    
    teacher_id: TeacherId = Field(
        description="Nombre del profesor que tiene la preferencia."
    )
    time: TimeSelector = Field(
        description="El momento temporal que el profesor prefiere o desea evitar."
    )
    preference: Literal["prefer", "avoid"] = Field(
        description="Indica si el profesor prefiere ('prefer') o evita ('avoid') este horario."
    )
    weight: int = Field(
        default=1, ge=1,  le=5,
        description="Nivel de prioridad de esta preferencia (1 a 5)."
    )

class SubjectTimePreferenceConstraint(BaseModel):
    """Preferencia pedagógica para una materia."""
    model_config = ConfigDict(frozen=True)
    type: Literal["subject_time_preference"] = "subject_time_preference"
    
    subject_id: SubjectId = Field(
        description="Nombre de la materia o asignatura que tiene la preferencia horaria."
    )
    time: TimeSelector = Field(
        description="El momento temporal preferido o evitado para esta materia."
    )
    preference: Literal["prefer", "avoid"] = Field(
        description="Indica si es mejor ('prefer') o peor ('avoid') dictar la materia en este horario."
    )
    weight: int = Field(
        default=1, ge=1,  le=5,
        description="Nivel de prioridad de esta preferencia (1 a 5)."
    )

class MaxConsecutiveWorkConstraint(BaseModel):
    """Límite de bloques consecutivos trabajando sin descanso."""
    model_config = ConfigDict(frozen=True)
    type: Literal["max_consecutive_work"] = "max_consecutive_work"
    
    teacher_id: TeacherId = Field(
        description="Nombre del profesor que requiere un límite de horas seguidas."
    )
    max_consecutive_blocks: int = Field(
        ge=1, 
        description="Número máximo de bloques que el profesor puede trabajar sin un descanso."
    )
    weight: int = Field(
        default=1, ge=1,  le=5,
        description="Nivel de prioridad de esta restricción (1 a 5)."
    )

ConstraintIR = Annotated[
    Union[
        UnavailabilityConstraint,
        MinDaysBetweenLessonsConstraint,
        MaxBlocksPerDayConstraint,
        SynchronizedLessonsConstraint,
        PreassignedTimeslotConstraint,
        AvoidGapsConstraint,
        CompactDaysConstraint,
        TeacherTimePreferenceConstraint,
        SubjectTimePreferenceConstraint,
        MaxConsecutiveWorkConstraint,
    ],
    Field(discriminator="type")
]