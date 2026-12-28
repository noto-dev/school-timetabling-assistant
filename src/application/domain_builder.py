from typing import List, Dict, Type, Callable, Tuple
from src.domain.entities import School
from src.domain.constraints import (
    ConstraintIR, TimeSelector, UnavailabilityConstraint, MinDaysBetweenLessonsConstraint,
    MaxBlocksPerDayConstraint, SynchronizedLessonsConstraint, PreassignedTimeslotConstraint,
    AvoidGapsConstraint, CompactDaysConstraint, TeacherTimePreferenceConstraint,
    SubjectTimePreferenceConstraint, MaxConsecutiveWorkConstraint
)
from src.domain.math_constraints import (
    MathConstraint, MathUnavailability, MathMinDaysBetweenLessons, MathMaxBlocksPerDay,
    MathSynchronizedLessons, MathPreassignedTimeslot, MathAvoidGaps, MathCompactDays,
    MathTimePreference, MathMaxConsecutiveWork,TimeCoordinate
)
from src.infrastructure.logger import get_logger
logger = get_logger(__name__)

USE_CUSTOM_WEIGHTS = False
DEFAULT_SOFT_WEIGHT = 1

class DomainConstraintBuilder:
    """
    Traducción Semántica a Matemática: Convierte los conceptos abstractos de la ConstraintIR (ej. "lunes", "mañana") en 
    coordenadas matriciales exactas (day_index, block_index) que el solver puede procesar.
    """
    def __init__(self, school: School):
        self.school = school
        # Creamos un diccionario  para traducir días (Enum) a índices enteros. # Ej: {DayOfWeek.MONDAY: 0, DayOfWeek.TUESDAY: 1, ...}
        self.day_to_index = {day: idx for idx, day in enumerate(school.working_days)}
    
        # Mapea el tipo de la ConstraintIR a una FUNCIÓN que retorna un MathConstraint.
        self._translators: Dict[Type[ConstraintIR], Callable[[ConstraintIR], MathConstraint]] = {
            UnavailabilityConstraint: self._translate_unavailability,
            PreassignedTimeslotConstraint: self._translate_preassigned,
            TeacherTimePreferenceConstraint: self._translate_teacher_pref,
            SubjectTimePreferenceConstraint: self._translate_subject_pref,
            
            MinDaysBetweenLessonsConstraint: lambda c: MathMinDaysBetweenLessons(
                course_id=c.course_id, min_days=c.min_days
            ),
            MaxBlocksPerDayConstraint: lambda c: MathMaxBlocksPerDay(
                teacher_id=c.teacher_id, group_id=c.group_id, max_blocks=c.max_blocks
            ),
            SynchronizedLessonsConstraint: lambda c: MathSynchronizedLessons(
                course_id_1=c.course_id_1, course_id_2=c.course_id_2
            ),
            # Restricciones blandas: el peso pasa por _soft_weight()
            AvoidGapsConstraint: lambda c: MathAvoidGaps(
                teacher_id=c.teacher_id, group_id=c.group_id, weight=self._soft_weight(c)
            ),
            CompactDaysConstraint: lambda c: MathCompactDays(
                teacher_id=c.teacher_id, weight=self._soft_weight(c)
            ),
            MaxConsecutiveWorkConstraint: lambda c: MathMaxConsecutiveWork(
                teacher_id=c.teacher_id, max_consecutive_blocks=c.max_consecutive_blocks, weight=self._soft_weight(c)
            ),
        }

    @staticmethod
    def _soft_weight(constraint: ConstraintIR) -> int:
        """ Peso que se envía al solver para una restricción blanda."""
        return constraint.weight if USE_CUSTOM_WEIGHTS else DEFAULT_SOFT_WEIGHT

    def resolve_time_selector(self, selector: TimeSelector) -> List[TimeCoordinate]:
        """ Convierte un TimeSelector (ej. "Lunes a la mañana") en una lista de coordenadas matriciales  (ej. [(0,0), (0,1), (0,2)])."""
        # Resolución del día: si el selector especifica un día, obtenemos su índice. Si es None, aplica a todos los días.
        target_days = [self.day_to_index[selector.day]] if selector.day else list(self.day_to_index.values())
        # Resolución bloque/turno
        target_blocks = []
        if selector.block_index is not None:  # Si el usuario pidió un bloque exacto (ej. bloque 3), usamos solo ese.
            target_blocks = [selector.block_index]
        elif selector.period: # Si pidió un turno (ej. "morning"), buscamos qué bloques corresponden a ese turno en la escuela.
            # get() retorna una lista vacía si el turno no existe, evitando errores.
            target_blocks = self.school.period_mappings.get(selector.period, [])
        else:
            # Si no especificó ni bloque ni turno, aplica a TODOS los bloques del día.
            target_blocks = list(range(self.school.blocks_per_day))

        # Generamos todas las combinaciones posibles de (día, bloque) resultantes.
        coordinates = [(d, t) for d in target_days for t in target_blocks]

        if not coordinates:
            raise ValueError(f"El selector de tiempo {selector.model_dump(exclude_none=True)} no corresponde a ningún bloque.")
        return coordinates               

    def build(self, constraints: List[ConstraintIR]) -> List[MathConstraint]:
        """ Método principal. Recibe la lista de restricciones semánticas y devuelve las matemáticas."""
        math_constraints, _ = self.build_with_sources(constraints)
        return math_constraints
   
    def build_with_sources(self, constraints: List[ConstraintIR]) -> Tuple[List[MathConstraint], List[int]]:
        """
        Igual que build(), pero devuelve además, para cada restricción matemática, la posición
        desde 0 de la restricción de la que proviene.
        """
        math_constraints = [] # Lista acumuladora
        sources = [] # Posición de origen de cada restricción matemática

        for position, c in enumerate(constraints): # Iteramos sobre cada restricción semántica
            # Buscamos la función traductora correspondiente al tipo exacto de la restricción
            translator = self._translators.get(type(c))
            
            if not translator:
                logger.error(f"No hay traductor registrado para {type(c)}")
                continue 
            try:
                # Ejecuta la función traductora pasando la restricción y guarda el resultado
                math_constraints.append(translator(c))
                # Recordamos de qué restricción semántica proviene
                sources.append(position)
            except Exception as e:
                # Si ocurre un error (ej. un día no existe en el diccionario),lo registra
                logger.error(f"Error al traducir restricción {c.type}: {e}")

        return math_constraints, sources # Listas listas para ser consumidas por OR-Tools
 
    def _translate_unavailability(self, c: UnavailabilityConstraint) -> MathUnavailability:
        """Traduce indisponibilidad resolviendo el selector de tiempo a coordenadas."""
        return MathUnavailability(
            teacher_id=c.teacher_id, 
            group_id=c.group_id, 
            coordinates=self.resolve_time_selector(c.time) 
        )

    def _translate_preassigned(self, c: PreassignedTimeslotConstraint) -> MathPreassignedTimeslot:
        """Traduce la preasignación semántica a índices matriciales."""
        return MathPreassignedTimeslot(
            course_id=c.course_id, 
            day_index=self.day_to_index[c.day], # Traducimos el Enum del día a su índice entero (0 a D-1)
            block_index=c.block_index # Pasamos el índice del bloque directamente
        )

    def _translate_teacher_pref(self, c: TeacherTimePreferenceConstraint) -> MathTimePreference:
        """Convierte la preferencia de un profesor en una MathTimePreference."""
        return MathTimePreference(
            teacher_id=c.teacher_id, 
            coordinates=self.resolve_time_selector(c.time), 
            preference=c.preference, 
            weight=self._soft_weight(c)
        )

    def _translate_subject_pref(self, c: SubjectTimePreferenceConstraint) -> MathTimePreference:
        """Convierte la preferencia de una materia en una MathTimePreference."""
        return MathTimePreference(
            subject_id=c.subject_id, 
            coordinates=self.resolve_time_selector(c.time), 
            preference=c.preference, 
            weight=self._soft_weight(c)
        )

