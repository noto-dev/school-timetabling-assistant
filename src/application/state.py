from typing import List, Optional, Dict, Any, TypedDict, Annotated, NamedTuple
import operator
from pydantic import BaseModel, Field, model_validator
from src.domain.entities import Teacher, Subject, StudentGroup, Course, Lesson, School
from src.domain.constraints import ConstraintIR

class KnowledgeBase(BaseModel):
    """
    Almacena todas las entidades estáticas de la escuela.
    """
    teachers: List[Teacher] = Field(default_factory=list)
    subjects: List[Subject] = Field(default_factory=list)
    groups: List[StudentGroup] = Field(default_factory=list)
    courses: List[Course] = Field(default_factory=list)
    lessons: List[Lesson] = Field(default_factory=list)

# Campos "ajustables" de una restricción: valores que el usuario puede cambiar
ADJUSTABLE_FIELDS = {"weight", "preference", "max_blocks", "max_consecutive_blocks", "min_days"}


class AddResult(NamedTuple):
    """Resultado de añadir una restricción al repositorio."""
    status: str
    # Restricción reemplazada, solo cuando status == "replaced"
    previous: Optional[Any] = None


class ConstraintRepository(BaseModel):
    """
    Almacena las restricciones (ConstraintIR) que han sido extraídas,
    validadas y confirmadas exitosamente por el sistema.
    """
    constraints: List[ConstraintIR] = Field(default_factory=list)

    @staticmethod
    def _identity(constraint: ConstraintIR) -> Dict[str, Any]:
        """Identidad de una restricción: todos sus campos salvo los ajustables."""
        return constraint.model_dump(exclude=ADJUSTABLE_FIELDS)

    def add_constraint(self, constraint: ConstraintIR) -> AddResult:
        """
        Añade una restricción al repositorio:
            - "duplicate": ya existía una idéntica, no se añade.
            - "replaced": existía la misma restricción con otros valores ajustables (peso, preferencia, límites). se reemplaza por la nueva para evitar
            restricciones contradictorias o repetidas.
            - "added": es nueva.
        """
        for i, existing in enumerate(self.constraints):
            if existing == constraint:
                return AddResult("duplicate")
            if self._identity(existing) == self._identity(constraint):
                self.constraints[i] = constraint
                return AddResult("replaced", existing)
        self.constraints.append(constraint)
        return AddResult("added")

    def clear(self) -> None:
        """Elimina todas las restricciones (útil para reinicios)."""
        self.constraints.clear()

    def remove(self, position: int) -> ConstraintIR:
        """Elimina y devuelve la restricción en esa posición (desde 0)."""
        if not 0 <= position < len(self.constraints):
            raise IndexError(f"No hay una restricción en la posición {position + 1}.")
        return self.constraints.pop(position)

class SystemState(BaseModel):
    """
    Representa la instancia completa del problema de Timetabling.
    """
    school: Optional[School] = None
    knowledge_base: KnowledgeBase = Field(default_factory=KnowledgeBase)
    repository: ConstraintRepository = Field(default_factory=ConstraintRepository)

    @model_validator(mode="after")
    def _check_integrity(self) -> "SystemState":
        """
        Valida la coherencia de los datos base al crear o cargar el estado.
        Sin esta comprobación, un dato inconsistente (ej. una lección más larga
        que el día).
        """
        kb = self.knowledge_base
        problems = []
        teacher_ids = {t.id for t in kb.teachers}
        subject_ids = {s.id for s in kb.subjects}
        group_ids = {g.id for g in kb.groups}
        course_ids = {c.id for c in kb.courses}

        # Cada curso debe asociarse a un docente, una materia y un grupo existentes
        for c in kb.courses:
            if c.teacher_id not in teacher_ids:
                problems.append(f"El curso {c.id} se asocia a un docente inexistente ({c.teacher_id}).")
            if c.subject_id not in subject_ids:
                problems.append(f"El curso {c.id} se asocia a una materia inexistente ({c.subject_id}).")
            if c.group_id not in group_ids:
                problems.append(f"El curso {c.id} se asocia a un grupo inexistente ({c.group_id}).")

        for lesson in kb.lessons:
            # Cada lección debe pertenecer a un curso existente
            if lesson.course_id not in course_ids:
                problems.append(f"La lección {lesson.id} se asocia a un curso inexistente ({lesson.course_id}).")
            # Una lección no puede durar más bloques de los que tiene el día
            if self.school and lesson.duration > self.school.blocks_per_day:
                problems.append(
                    f"La lección {lesson.id} dura {lesson.duration} bloques, pero el día "
                    f"tiene {self.school.blocks_per_day}."
                )

        if problems:
            raise ValueError("Datos base inválidos: " + " ".join(problems))
        return self

class ClarificationContext(BaseModel):
    """
    Guarda todo el contexto necesario cuando el sistema pausa la ejecución
    para pedirle al usuario que desambigüe una entidad.
    """
    # La frase original que disparó la extracción (ej. "El profe Juan no viene")
    original_input: str
    # El JSON crudo extraído por el LLM hasta el momento
    raw_constraint: Dict[str, Any]
    # El nombre del campo exacto que no se pudo vincular (ej. "teacher_id")
    ambiguous_field: str
    # Etiquetas legibles de los candidatos si hubo colisión (ej. ["Juan Perez", "Juan Gomez"])
    candidates: List[str] = Field(default_factory=list)
    # Mapa etiqueta -> ID, para resolver la elección del menú sin volver a vincular texto
    options: Dict[str, str] = Field(default_factory=dict)


class MissingSlotContext(BaseModel):
    """Clase que guarda el contexto cuando faltan datos en una restricción"""
    # El tipo de restricción que se está intentando construir
    constraint_type: str
    # Lista de nombres de los campos que faltan
    missing_fields: List[str]
    # El JSON con los datos que el LLM ya logró extraer
    partial_json: Dict[str, Any]
    original_input: str
    system_question: str
    # True si basta con completar uno de los campos (ej. profesor o grupo).
    alternatives: bool = False

class ConversationState(TypedDict):
    """Estado que fluye a través de los nodos de LangGraph."""
    # Entrada actual del usuario
    user_input: str
    # Contexto si estamos resolviendo una ambigüedad de entidades
    pending_clarification: Optional[ClarificationContext]
    # Contexto si estamos resolviendo campos faltantes 
    pending_missing_slots: Optional[MissingSlotContext]
    # Mensaje del sistema pidiendo aclaración al usuario
    clarification_request: Optional[str]
    # Lista de restricciones extraídas 
    extracted_constraints: Annotated[List[ConstraintIR], operator.add]
    # Respuesta final del sistema
    system_response: Optional[str]
    # Lista de errores acumulados
    errors: Annotated[List[str], operator.add]
    # True si la restricción de este turno se completó respondiendo a una pregunta
    # del sistema. El validador lo usa para no volver a preguntar
    # lo mismo.
    slot_filled: bool
    # Frase con la que el usuario empezó la restricción en curso.
    original_input: Optional[str]


    




