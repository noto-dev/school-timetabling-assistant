# OK 
import json
from typing import Type, Dict, Literal, Optional, Any
from pydantic import BaseModel, Field, create_model
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from src.infrastructure.logger import get_logger
from src.infrastructure.prompts import get_classification_prompt, get_extraction_prompt, get_state_completion_prompt
from src.infrastructure.llm_provider import get_default_llm

from src.domain.constraints import (
    ConstraintIR, UnavailabilityConstraint, MinDaysBetweenLessonsConstraint,
    MaxBlocksPerDayConstraint, SynchronizedLessonsConstraint, PreassignedTimeslotConstraint,
    AvoidGapsConstraint, CompactDaysConstraint, TeacherTimePreferenceConstraint,
    SubjectTimePreferenceConstraint, MaxConsecutiveWorkConstraint
)
from src.application.state import MissingSlotContext
from src.application.exceptions import ClassificationError, ExtractionError, StateCompletionError

logger = get_logger(__name__)

class ConstraintClassificationResult(BaseModel):
    """Esquema para la clasificación de la restricción."""
    rationale: str = Field(
        description="Explica paso a paso tu análisis de la frase del usuario y por qué descartas otras opciones."
    )
    constraint_type: Literal[
        "unavailability", "min_days_between_lessons", "max_blocks_per_day",
        "synchronized_lessons", "preassigned_timeslot", "avoid_gaps",
        "compact_days", "teacher_time_preference", "subject_time_preference",
        "max_consecutive_work", "unknown"
    ] = Field(description="El tipo de restricción final identificada.")

SCHEMA_REGISTRY: Dict[str, Type[BaseModel]] = {
    "unavailability": UnavailabilityConstraint,
    "min_days_between_lessons": MinDaysBetweenLessonsConstraint,
    "max_blocks_per_day": MaxBlocksPerDayConstraint,
    "synchronized_lessons": SynchronizedLessonsConstraint,
    "preassigned_timeslot": PreassignedTimeslotConstraint,
    "avoid_gaps": AvoidGapsConstraint,
    "compact_days": CompactDaysConstraint,
    "teacher_time_preference": TeacherTimePreferenceConstraint,
    "subject_time_preference": SubjectTimePreferenceConstraint,
    "max_consecutive_work": MaxConsecutiveWorkConstraint,
}


class SemanticInterpreter:
    """
    Intérprete semántico basado en un pipeline de 2 etapa con
    """
    def __init__(
        self,
        llm: Optional[BaseChatModel] = None,
        classification_prompt: Optional[ChatPromptTemplate] = None,
        extraction_prompt: Optional[ChatPromptTemplate] = None,
        state_completion_prompt: Optional[ChatPromptTemplate] = None,
        last_block: int = 5
    ):
        self.last_block = last_block
        self.llm = llm or get_default_llm()
        self.classification_prompt = classification_prompt or get_classification_prompt()
        self.extraction_prompt = extraction_prompt or get_extraction_prompt()
        self.state_completion_prompt = state_completion_prompt or get_state_completion_prompt()
        self.classifier_llm = self.llm.with_structured_output(ConstraintClassificationResult)


    ##
    def _extract_with_cot(
        self,
        prompt: ChatPromptTemplate,
        target_schema: Type[BaseModel],
        input_data: Dict[str, Any],
        log_label: str = "CHAIN OF THOUGHT"
    ) -> BaseModel:
        """
        Extracción de los datos del esquema solicitado
        """
        wrapped_schema = create_model(
            f"{target_schema.__name__}CoTWrapper",
            rationale=(str, Field(description="Explica paso a paso qué entidades y tiempos mencionó el usuario y cómo aplicarás las reglas de mapeo.")),
            extracted_data=(target_schema, Field(description="Los datos extraídos estrictamente según el esquema solicitado."))
        )
        structured_llm = self.llm.with_structured_output(wrapped_schema)
        execution_chain = prompt | structured_llm
        wrapper_result = execution_chain.invoke(input_data)
        logger.info(f"[{log_label} RATIONALE]: {wrapper_result.rationale}")
        return wrapper_result.extracted_data

    ##
    def _classify_constraint(self, user_input: str) -> ConstraintClassificationResult:
        """Ejecuta la Etapa 1 del pipeline: Clasificación del tipo de restricción que expresa el usuario."""
        chain = self.classification_prompt | self.classifier_llm
        try:
            result: ConstraintClassificationResult = chain.invoke({"user_input": user_input})
        except Exception as e:
            logger.error(f"Error en clasificación: {e}")
            raise ClassificationError(text=user_input, reason=str(e)) from e

        logger.info(f"[ETAPA 1 RAZONAMIENTO]: {result.rationale}")
        logger.info(f"[ETAPA 1 CONSTRAINT]: {result.constraint_type}")
        return result

    ##
    def extract_constraint(self, user_input: str) -> Optional[ConstraintIR]:
        """
        Ejecuta el pipeline completo de 2 etapas (clasificación-extracción).
        """
        logger.info(f"Procesando frase: '{user_input}'")
        
        # Etapa 1: Clasificamos la restricción
        classification = self._classify_constraint(user_input)
        constraint_type = classification.constraint_type

        if constraint_type == "unknown" or constraint_type not in SCHEMA_REGISTRY:
            logger.warning("Tipo de restricción desconocido o no soportado.")
            return None

        # Fase 2: Obtenemos el esquema Pydantic correspondiente al tipo de restricción clasificado
        target_schema = SCHEMA_REGISTRY[constraint_type]
        try:
            extracted_constraint = self._extract_with_cot(
                prompt=self.extraction_prompt,
                target_schema=target_schema,
                input_data={"user_input": user_input, "last_block": self.last_block},
                log_label="ETAPA 2"
            )
        except Exception as e:
            logger.error(f"Error en extracción de argumentos: {e}")
            raise ExtractionError(constraint_type=constraint_type, reason=str(e)) from e

        logger.info(f"[ETAPA 2 EXTRACCIÓN]: {extracted_constraint.model_dump_json(indent=2)}")
        return extracted_constraint

##
    def complete_constraint(self, user_input: str, context: MissingSlotContext) -> Optional[ConstraintIR]:
        """
        Completa una restricción a la cual le faltan datos
        El LLM recibe el JSON parcial y devuelve la restricción completa con el esquema base.
        """
        logger.info(f"Completando restricción '{context.constraint_type}'. Faltantes: {context.missing_fields}")
        base_schema = SCHEMA_REGISTRY.get(context.constraint_type)
        if not base_schema:
            logger.error(f"Esquema no encontrado para el tipo: {context.constraint_type}")
            return None

        try:
            # Template con los campos del esquema, en el orden del esquema, con null en los que no tienen valor. 
            template = self._build_template(base_schema, context.partial_json)
            # Lllamamos al LLM.
            completed = self._extract_with_cot(
                prompt=self.state_completion_prompt,
                target_schema=base_schema,
                input_data={
                    "constraint_type": context.constraint_type,
                    "missing_fields": ", ".join(context.missing_fields),
                    "partial_json": json.dumps(template, indent=2, ensure_ascii=False),
                    "original_input": context.original_input,
                    "system_question": context.system_question,
                    "last_block": self.last_block,
                    "user_input": user_input
                },
                log_label="STATE COMPLETION"
            )

            # Restauramos los campos que ya estaban completos si el LLM los modificó
            completed_dict = self._protect_existing_fields(
                context.partial_json,
                completed.model_dump(mode="json"),
            )
            # Validamos de nuevo con el esquema base (por si la restauración cambió algo)
            completed_constraint = base_schema.model_validate(completed_dict)
        except Exception as e:
            logger.error(f"Error en completado de estado (State Completion): {e}")
            raise StateCompletionError(constraint_type=context.constraint_type, reason=str(e)) from e
        logger.info(f"Completado de estado exitoso: {completed_constraint.model_dump_json(indent=2)}")
        # Retornamos la restricción completamente ensamblada y validada por Pydantic
        return completed_constraint

    @staticmethod
    def _build_template(base_schema: Type[BaseModel], partial: Dict[str, Any]) -> Dict[str, Any]:
        """
        Devuelve el estado parcial con todos los campos del esquema (null si no tienen valor),
        en el orden del esquema. Si el parcial no es válido por sí solo (ej. le falta un
        campo obligatorio), se envía tal cual: el LLM igual recibe los datos conocidos.
        """
        try:
            return base_schema.model_validate(partial).model_dump(mode="json")
        except Exception:
            return json.loads(json.dumps(partial, default=str))

    @staticmethod
    def _flatten(data: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
        """Aplana un dict anidado a rutas con punto: {"time": {"day": "monday"}} -> {"time.day": "monday"}."""
        flat: Dict[str, Any] = {}
        for key, value in data.items():
            path = f"{prefix}{key}"
            if isinstance(value, dict):
                flat.update(SemanticInterpreter._flatten(value, f"{path}."))
            else:
                # Las listas (ej. course_ids) se tratan como un único valor
                flat[path] = value
        return flat

    @staticmethod
    def _protect_existing_fields(partial: Dict[str, Any], completed: Dict[str, Any]) -> Dict[str, Any]:
        """
        El LLM debe reescribir todo el JSON y podría "corregir" datos
        ya resueltos.Todo campo que tenía valor en el JSON parcial se restaura a ese valor.
        """
        result = json.loads(json.dumps(completed))  # copia profunda
        # Normalizamos el parcial a tipos JSON (ej. enums -> texto) para comparar igual con igual
        partial = json.loads(json.dumps(partial, default=str))
        for path, original in SemanticInterpreter._flatten(partial).items():
            keys = path.split(".")
            node = result
            # Recorremos (o recreamos, si el LLM la borró) la ruta hasta el campo
            for key in keys[:-1]:
                if not isinstance(node.get(key), dict):
                    node[key] = {}
                node = node[key]
            if node.get(keys[-1]) != original:
                #El LLM modificó un campo que ya estaba completo, se restaura el original.
                node[keys[-1]] = original
        return result
