#OK
from typing import List, Tuple, Optional, Literal
from pydantic import BaseModel, ConfigDict
from src.domain.entities import TeacherId, SubjectId, StudentGroupId, CourseId

# Coordenada temporal exacta en la matriz del solver: (day_index, block_index)
TimeCoordinate = Tuple[int, int]

class MathConstraint(BaseModel):
    model_config = ConfigDict(frozen=True)

class MathUnavailability(MathConstraint):
    teacher_id: Optional[TeacherId] = None
    group_id: Optional[StudentGroupId] = None
    # Lista de coordenadas exactas donde el recurso NO puede ser asignado
    coordinates: List[TimeCoordinate]

class MathMinDaysBetweenLessons(MathConstraint):
    course_id: CourseId
    min_days: int

class MathMaxBlocksPerDay(MathConstraint):
    teacher_id: Optional[TeacherId] = None
    group_id: Optional[StudentGroupId] = None
    max_blocks: int

class MathSynchronizedLessons(MathConstraint):
    course_id_1: CourseId
    course_id_2: CourseId

class MathPreassignedTimeslot(MathConstraint):
    course_id: CourseId
    day_index: int
    block_index: int

class MathAvoidGaps(MathConstraint):
    teacher_id: Optional[TeacherId] = None
    group_id: Optional[StudentGroupId] = None
    weight: int

class MathCompactDays(MathConstraint):
    teacher_id: TeacherId
    weight: int

class MathTimePreference(MathConstraint):
    teacher_id: Optional[TeacherId] = None
    subject_id: Optional[SubjectId] = None
    coordinates: List[TimeCoordinate]
    preference: Literal["prefer", "avoid"]
    weight: int

class MathMaxConsecutiveWork(MathConstraint):
    teacher_id: TeacherId
    max_consecutive_blocks: int
    weight: int

