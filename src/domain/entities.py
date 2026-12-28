# OK
from typing import NewType, List, Dict 
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, model_validator

TeacherId = NewType("TeacherId", str)
SubjectId = NewType("SubjectId", str)
StudentGroupId = NewType("StudentGroupId", str)
CourseId = NewType("CourseId", str)
LessonId = NewType("LessonId", str)
SchoolId = NewType("SchoolId", str)

class DayOfWeek(str, Enum):
    """Días de la semana."""
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"

class TimePeriod(str, Enum):
    """Períodos del día para mapeo de bloques."""
    MORNING = "morning"
    AFTERNOON = "afternoon"
    NIGHT = "night"

class Teacher(BaseModel):
    """Docente que imparte una o más materias."""
    model_config = ConfigDict(frozen=True)
    id: TeacherId
    name: str

class Subject(BaseModel):
    """Materia/asignatura."""
    model_config = ConfigDict(frozen=True)
    id: SubjectId
    name: str

class StudentGroup(BaseModel):
    """Grupo de estudiantes que comparten el mismo curso."""
    model_config = ConfigDict(frozen=True)
    id: StudentGroupId
    name: str

class Course(BaseModel):
    """Intersección  Subject + Teacher + StudentGroup."""
    model_config = ConfigDict(frozen=True)
    id: CourseId
    subject_id: SubjectId
    teacher_id: TeacherId
    group_id: StudentGroupId

class Lesson(BaseModel):
    """Lección correspondiente a un Curso"""
    model_config = ConfigDict(frozen=True)
    id: LessonId
    course_id: CourseId
    duration: int = Field(ge=1, description="Número de bloques consecutivos")

class School(BaseModel):
    """Configuración global de la institución educativa."""
    model_config = ConfigDict(frozen=True)
    id: SchoolId
    name: str
    working_days: List[DayOfWeek] = Field(min_length=1)
    blocks_per_day: int = Field(gt=0, description="Número de bloques por día")
    period_mappings: Dict[TimePeriod, List[int]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_period_mappings(self) -> "School":
        """Garantiza que cada turno apunte a bloques existentes (0 a blocks_per_day - 1)."""
        # Los días repetidos producían índices de día inconsistentes en el builder
        if len(set(self.working_days)) != len(self.working_days):
            raise ValueError("Hay días lectivos repetidos en la configuración de la escuela.")
        for period, blocks in self.period_mappings.items():
            invalid = [b for b in blocks if b < 0 or b >= self.blocks_per_day]
            if invalid:
                raise ValueError(
                    f"El turno '{period.value}' usa bloques fuera de rango {invalid}; "
                    f"la escuela tiene {self.blocks_per_day} bloques por día."
                )
        return self  