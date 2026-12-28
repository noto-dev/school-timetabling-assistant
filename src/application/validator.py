#OK
from typing import Any
from src.application.state import SystemState
from src.domain.constraints import (
    ConstraintIR, UnavailabilityConstraint, MinDaysBetweenLessonsConstraint,
    MaxBlocksPerDayConstraint, SynchronizedLessonsConstraint, PreassignedTimeslotConstraint,
    AvoidGapsConstraint, CompactDaysConstraint, TeacherTimePreferenceConstraint,
    SubjectTimePreferenceConstraint, MaxConsecutiveWorkConstraint
)
# NUEVO: Importamos la excepción específica para manejar el Slot-Filling incompleto
from src.application.exceptions import IncompleteSlotError
# Etiquetas legibles para no mostrar IDs ni valores internos al usuario
from src.application.labels import (
    day_label, period_label, teacher_name, subject_name, course_name,
)
# Importamos el logger transversal
from src.infrastructure.logger import get_logger

# Instanciamos el logger para este módulo
logger = get_logger(__name__)

# Excepción lanzada cuando una restricción no es válida
class SemanticValidationError(Exception):
    # Constructor que recibe el mensaje de error lógico
    def __init__(self, message: str):
        # Almacenamos el mensaje
        self.message = message
        super().__init__(f"Error de Validación Semántica: {message}")

class SemanticValidator:
    """
    Validador de las restricciones restricciones  
    """
   
    def __init__(self, state: SystemState):
        self.state = state
        self.school = state.school

    def _validate_time_selector(self, time_selector: Any, context: str) -> None:
        if not self.school:
            return
        # Si el selector especifica un día
        if hasattr(time_selector, "day") and time_selector.day is not None:
            # verificamos que el día pertenezca a los días lectivos de la escuela
            if time_selector.day not in self.school.working_days:
                raise SemanticValidationError(
                    f"El día '{day_label(time_selector.day)}' no es un día lectivo en esta escuela. "
                    f"Días válidos: {', '.join(day_label(d) for d in self.school.working_days)}."
                )
        
        # Si el selector especifica un índice de bloque exacto
        if hasattr(time_selector, "block_index") and time_selector.block_index is not None:
            # verificamos que no exceda la cantidad de bloques diarios de la escuela
            if time_selector.block_index >= self.school.blocks_per_day:
                raise SemanticValidationError(
                    f"El bloque {time_selector.block_index} excede el límite diario. "
                    f"La escuela solo tiene {self.school.blocks_per_day} bloques por día."
                )

        # Si el selector usa un turno, el turno debe estar definido en la escuela.
        period = getattr(time_selector, "period", None)
        if period is not None and getattr(time_selector, "block_index", None) is None:
            if not self.school.period_mappings.get(period):
                raise SemanticValidationError(
                    f"La escuela no define qué bloques corresponden al turno '{period_label(period)}'. "
                    f"Turnos definidos: {', '.join(period_label(p) for p in self.school.period_mappings) or 'ninguno'}."
                )

    def _require_teacher_or_group(self, constraint: ConstraintIR) -> None:
        """
        Exige que la restricción indique a quién se aplica (un profesor o un grupo).
        """
        if constraint.teacher_id is None and constraint.group_id is None:
            raise IncompleteSlotError(
                constraint_type=constraint.type,
                missing_fields=["teacher_id", "group_id"],
                partial_json=constraint.model_dump(exclude_none=True),
                alternatives=True
            )


    def _require_time(self, constraint: ConstraintIR, allow_whole_week: bool) -> None:
        """
        Exige que la restricción indique un tiempo (día, turno o bloque).
        Un selector vacío equivale a "toda la semana", Si el dato ya se le pidió (allow_whole_week=True), se acepta como "toda la semana".
        """
        time = constraint.time
        if allow_whole_week or time is None:
            return
        if time.day is None and time.period is None and time.block_index is None:
            raise IncompleteSlotError(
                constraint_type=constraint.type,
                missing_fields=["time.day", "time.period"],
                partial_json=constraint.model_dump(exclude_none=True),
                alternatives=True
            )


    def validate_constraint(self, constraint: ConstraintIR, allow_whole_week: bool = False) -> ConstraintIR:
        """
        Ejecuta las reglas de validación  sobre la restricción.        
        allow_whole_week: True si el momento ya se le preguntó al usuario en ese caso un selector de tiempo vacío se acepta como "toda la semana".
        """
        logger.debug(f"Validando: {constraint.type}")

        # Validación de selectores de tiempo
        if hasattr(constraint, "time") and constraint.time is not None:
            self._validate_time_selector(constraint.time, constraint.type)

        # Validaciones específicas por tipo de restricción
        match constraint:
            case PreassignedTimeslotConstraint():
                if self.school:
                    # Validamos que el día exigido sea un día lectivo
                    if constraint.day not in self.school.working_days:
                        raise SemanticValidationError(f"El día '{day_label(constraint.day)}' no es lectivo.")
                    # Validamos que el bloque no exceda el límite diario
                    if constraint.block_index >= self.school.blocks_per_day:
                        raise SemanticValidationError(f"El bloque {constraint.block_index} excede el límite diario.")
                    # Validamos que al menos una lección del curso quepa a partir de ese bloque
                    durations = [l.duration for l in self.state.knowledge_base.lessons if l.course_id == constraint.course_id]
                    if durations and constraint.block_index + min(durations) > self.school.blocks_per_day:
                        raise SemanticValidationError(
                            f"Ninguna lección del curso cabe a partir del bloque {constraint.block_index}. "
                        )

            case SubjectTimePreferenceConstraint():
                # Una preferencia sobre una materia sin cursos no tendría ningún efecto
                if not any(c.subject_id == constraint.subject_id for c in self.state.knowledge_base.courses):
                    raise SemanticValidationError(
                        f"La materia '{subject_name(self.state.knowledge_base, constraint.subject_id)}' aún no tiene cursos asignados. "
                    )
                # Una preferencia sin momento no indica qué horario se prefiere o se evita
                self._require_time(constraint, allow_whole_week)

            case MinDaysBetweenLessonsConstraint():
                if self.school:
                    # Calculamos el total de días lectivos de la semana
                    total_days = len(self.school.working_days)
                    # Es imposible pedir más días de separación que los días que tiene la semana
                    if constraint.min_days >= total_days:
                        raise SemanticValidationError(
                            f"No se puede exigir {constraint.min_days} días de separación. "
                            f"La escuela solo tiene {total_days} días lectivos en total."
                        )

            case MaxBlocksPerDayConstraint():
                if self.school:
                    # Un docente no puede trabajar más bloques de los que existen en un día
                    if constraint.max_blocks > self.school.blocks_per_day:
                        # Si lo supera, lanzamos el error semántico (Fail-Fast)
                        raise SemanticValidationError(
                            f"El límite de {constraint.max_blocks} bloques es imposible. "
                            f"El día solo tiene {self.school.blocks_per_day} bloques."
                        )
                self._require_teacher_or_group(constraint)

            case SynchronizedLessonsConstraint():
                # Un curso no puede sincronizarse consigo mismo
                if constraint.course_id_1 == constraint.course_id_2:
                    raise SemanticValidationError("No se puede sincronizar un curso consigo mismo.")
                
                course_1 = next((c for c in self.state.knowledge_base.courses if c.id == constraint.course_id_1), None)
                course_2 = next((c for c in self.state.knowledge_base.courses if c.id == constraint.course_id_2), None)
                # Dos cursos simultáneos no pueden compartir profesor
                if course_1 and course_2 and course_1.teacher_id == course_2.teacher_id:
                    raise SemanticValidationError(
                        f"Imposible sincronizar. Ambos cursos son dictados por el mismo profesor "
                        f"({teacher_name(self.state.knowledge_base, course_1.teacher_id)})."
                    )

                # Extraemos todas las lecciones pertenecientes al primer curso
                lessons_1 = [l for l in self.state.knowledge_base.lessons if l.course_id == constraint.course_id_1]
                # Extraemos todas las lecciones pertenecientes al segundo curso
                lessons_2 = [l for l in self.state.knowledge_base.lessons if l.course_id == constraint.course_id_2]
                
                # Regla 3: Ambos cursos deben tener exactamente la misma cantidad de lecciones
                if len(lessons_1) != len(lessons_2):
                    raise SemanticValidationError(
                        f"Imposible sincronizar. El curso '{course_name(self.state.knowledge_base, constraint.course_id_1)}' "
                        f"tiene {len(lessons_1)} lecciones, pero el curso "
                        f"'{course_name(self.state.knowledge_base, constraint.course_id_2)}' tiene {len(lessons_2)} lecciones."
                    )
                
                # Ordenamos ambas listas de lecciones de menor a mayor duración para emparejar las lecciones lógicamente equivalentes
                lessons_1.sort(key=lambda x: x.duration)
                lessons_2.sort(key=lambda x: x.duration)
                
                # Iteramos sobre los pares de lecciones
                for l1, l2 in zip(lessons_1, lessons_2):
                    # Cada par de lecciones debe tener exactamente la misma duración
                    if l1.duration != l2.duration:
                        raise SemanticValidationError(
                            f"Imposible sincronizar. Las duraciones de las lecciones son diferentes "
                            f"({l1.duration} bloques vs {l2.duration} bloques)."
                        )

            case UnavailabilityConstraint():
                self._require_teacher_or_group(constraint)
                self._require_time(constraint, allow_whole_week)

            case TeacherTimePreferenceConstraint():
                self._require_time(constraint, allow_whole_week)

            case MaxConsecutiveWorkConstraint():
                if self.school:
                    # El trabajo consecutivo no puede exceder la longitud del día
                    if constraint.max_consecutive_blocks > self.school.blocks_per_day:
                        raise SemanticValidationError(
                            f"El límite de {constraint.max_consecutive_blocks} bloques consecutivos es mayor "
                            f"que la cantidad de bloques por día ({self.school.blocks_per_day})."
                        )

            case AvoidGapsConstraint():
                self._require_teacher_or_group(constraint)

        # Registramos el éxito de la validación
        logger.info(f"Validación semántica exitosa para: {constraint.type}")
        return constraint

