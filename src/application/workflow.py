# OK
from langgraph.graph import StateGraph, START, END
from typing import Dict, Any, Literal
import unicodedata
from src.application.state import ConversationState, SystemState, ClarificationContext, MissingSlotContext
from src.application.exceptions import (
    GroundingError, AmbiguousEntityError, EntityNotFoundError, IncompleteSlotError,
    StateCompletionError, ClassificationError, ExtractionError,
)
from src.application.validator import SemanticValidationError
from src.application.labels import describe_missing_fields, describe_changes
from src.infrastructure.llm_interpreter import SemanticInterpreter
from src.application.grounder import EntityGrounder
from src.application.validator import SemanticValidator
from src.infrastructure.logger import get_logger
from src.infrastructure.llm_provider import get_default_llm
from langchain_core.prompts import ChatPromptTemplate

logger = get_logger(__name__)

# Campos que se pueden completar sin LLM cuando falta "profesor o grupo"
ENTITY_ALTERNATIVE_FIELDS = {"teacher_id", "group_id"}
# Prefijos con los que el usuario aclara si su respuesta es un profesor o un grupo
TEACHER_PREFIXES = {"profesor", "profesora", "profe", "docente", "maestro", "maestra"}
GROUP_PREFIXES = {"grupo", "curso", "division"}
# Palabras que cancelan un sub-diálogo (aclaración o slot-filling)
CANCEL_WORDS = ("cancelar", "abortar", "salir")


def is_cancel_command(text: str) -> bool:
    """
    Indica si el mensaje del usuario pide cancelar la operación en curso.
    Ignora mayúsculas, tildes y espacios, y acepta frases que empiezan
    por la palabra clave (ej. "Cancelar operación").
    """
    normalized = unicodedata.normalize("NFKD", text or "").encode("ASCII", "ignore").decode("utf-8")
    normalized = normalized.lower().strip()
    return any(normalized == word or normalized.startswith(word + " ") for word in CANCEL_WORDS)


class TimetablingWorkflow:
    """
    Orquestador basado en LangGraph 
    Modela el flujo, incluyendo sub-diálogos de clarificación y slot-filling.
    """
    def __init__(self, system_state: SystemState):
        self.system_state = system_state
        last_block = system_state.school.blocks_per_day - 1 if system_state.school else 5
        self.interpreter = SemanticInterpreter(last_block=last_block)
        self.grounder = EntityGrounder(system_state.knowledge_base)
        self.validator = SemanticValidator(system_state)
        self.responder_llm = get_default_llm(temperature=0.3)
        
        # Definimos el prompt para el nodo Responder 
        self.response_prompt = ChatPromptTemplate.from_messages([
            ("system", """Eres un asistente virtual para planificación escolar.
Tu objetivo es comunicar el resultado de la operación al usuario de forma clara y amable.
Si hay errores, explícalos de forma sencilla. 
Si se pide clarificación o faltan datos, haz la pregunta directamente al usuario.
Si fue un éxito, confírmalo brevemente."""),
            ("human", "Errores: {errors}\nClarificación/Faltantes: {clarification}\nÉxito: {success}\nGenera la respuesta:")
        ])

        self.graph = self._build_graph()

    def _build_graph(self):
        """Construye los nodos y las aristas condicionales."""
        # Inicializamos el grafo utilizando nuestro estado 
        workflow = StateGraph(ConversationState)

        # Registro de nodos
        workflow.add_node("interpreter", self.node_interpreter)
        workflow.add_node("grounder", self.node_grounder)
        workflow.add_node("validator", self.node_validator)
        workflow.add_node("store", self.node_store)
        workflow.add_node("responder", self.node_responder)
        workflow.add_conditional_edges(START, self.route_start)
        # Desde el intérprete, vamos al grounder (éxito) o al responder (error)
        workflow.add_conditional_edges("interpreter", self.route_interpreter)
        # Desde el grounder, vamos al validador (éxito) o al responder (ambigüedad/error)
        workflow.add_conditional_edges("grounder", self.route_grounder)
        # Desde el validador, vamos al store (éxito) o al responder (incompleto/inválido)
        workflow.add_conditional_edges("validator", self.route_validator)
        # Desde el store, siempre vamos al responder para confirmar el guardado
        workflow.add_edge("store", "responder")
        # Desde el responder, el ciclo termina y devuelve el control al usuario
        workflow.add_edge("responder", END)
        # Compilamos el grafo para optimizar su ejecución
        return workflow.compile()


    def node_interpreter(self, state: ConversationState) -> Dict[str, Any]:
        """Nodo 1: Extrae restricción o resuelve Slot-Filling incompleto."""
        logger.info("[NODO] Interpreter")
        
        # Si hay un contexto de Slot-Filling pendiente...
        if state.get("pending_missing_slots"):
            ctx = state["pending_missing_slots"]
            user_input = state["user_input"]
            
            # usuario cancela la operación
            if is_cancel_command(user_input):
                # Limpiamos el contexto y registramos el error de cancelación
                return {"pending_missing_slots": None, "clarification_request": None, "errors": ["Operación cancelada."]}
            
            # Si falta "profesor o grupo", la respuesta es un nombre: la resolvemos con el grounder. 
            if ctx.alternatives and set(ctx.missing_fields) <= ENTITY_ALTERNATIVE_FIELDS:
                return self._fill_teacher_or_group(user_input, ctx)

            # Invocamos el completado de estado (LLM: JSON parcial -> restricción completa)
            try:
                constraint = self.interpreter.complete_constraint(user_input, ctx)
            except StateCompletionError as e:
                # El LLM no logró completar la restricción. No descartamos lo ya cargado:  el contexto pendiente se mantiene y volvemos a hacer la pregunta.
                logger.warning(f"Completado de la restricción fallido: {e.reason}")
                return {"clarification_request": (
                    "No pude entender el dato faltante. "
                    f"{ctx.system_question} (o escribe 'cancelar')"
                )}
            
            if constraint:
                # Si tuvo éxito, limpiamos el contexto y pasamos la restricción completada.
                # slot_filled indica al validador que el tiempo ya se le preguntó al usuario
                # (así un tiempo vacío se acepta como "toda la semana").
                time_was_asked = any(f.startswith("time.") for f in ctx.missing_fields)
                return {"extracted_constraints": [constraint], "pending_missing_slots": None,
                        "clarification_request": None, "slot_filled": time_was_asked,
                        "original_input": ctx.original_input}
            else:
                # Si falló, registramos el error
                return {"errors": ["No pude extraer la información faltante. Intenta de nuevo."]}
        
        # Si no hay contexto pendiente, procesamos la frase desde cero
        else:
            try:
                constraint = self.interpreter.extract_constraint(state["user_input"])
            except (ClassificationError, ExtractionError) as e:
                # Falló el modelo de lenguaje (ej. Ollama caído o respuesta inválida), no la
                # frase del usuario.
                logger.warning(f"Fallo del intérprete: {e}")
                return {"errors": [
                    "No pude analizar la frase porque falló el modelo de lenguaje. "
                    "Verifica que Ollama esté en ejecución e inténtalo de nuevo."
                ]}
            if constraint:
                # Retornamos la restricción. LangGraph la añade a la lista
                return {"extracted_constraints": [constraint]}
            else:
                return {"errors": ["No pude entender qué restricción intentas definir."]}

    def _fill_teacher_or_group(self, user_input: str, ctx: MissingSlotContext) -> Dict[str, Any]:
        """
        Completa una restricción a la que le falta "profesor o grupo" sin usar el LLM.
        - Si la respuesta corresponde solo a un profesor (o solo a un grupo), se usa ese campo.
          El texto se deja tal cual para que el nodo Grounder lo vincule.
        - Si corresponde a ambos, se pide precisar ("profesor X" o "grupo X").
        - Si no corresponde a ninguno, la pregunta sigue abierta (no se pierde el contexto).
        """
        from src.infrastructure.llm_interpreter import SCHEMA_REGISTRY
        # Un prefijo explícito ("profesor Juan", "grupo 5to A") restringe la búsqueda
        normalized = unicodedata.normalize("NFKD", user_input).encode("ASCII", "ignore").decode("utf-8").lower().strip()
        first_word = normalized.split(" ", 1)[0] if normalized else ""
        fields = [f for f in ("teacher_id", "group_id") if f in ctx.missing_fields]
        if first_word in TEACHER_PREFIXES:
            fields = [f for f in fields if f == "teacher_id"]
        elif first_word in GROUP_PREFIXES:
            fields = [f for f in fields if f == "group_id"]

        # Con un prefijo explícito el campo ya está decidido: el Grounder lo vinculará
        # (incluida la búsqueda relacional, ej. "profesor de Física") o volverá a preguntar.
        # Sin prefijo, buscamos en qué campos la respuesta nombra a alguna entidad.
        value = user_input.strip()
        if len(fields) == 1 and first_word in TEACHER_PREFIXES | GROUP_PREFIXES:
            matching = fields
            # Quitamos el prefijo: el nombre a anclar es "Turing", no "profesor Turing"
            value = value.split(" ", 1)[1].strip() if " " in value else value
        else:
            matching = [f for f in fields if self.grounder.names_entity(f, value)]

        if len(matching) == 1:
            constraint_dict = {**ctx.partial_json, matching[0]: value}
            constraint = SCHEMA_REGISTRY[ctx.constraint_type].model_validate(constraint_dict)
            # slot_filled = False: se preguntó por el profesor o grupo, no por el momento.
            # Con True, "no puede" + "Grace" se guardaba como indisponibilidad de toda la semana.
            # Si el nombre es ambiguo, la aclaración debe conservar la frase original
            return {"extracted_constraints": [constraint], "pending_missing_slots": None,
                    "clarification_request": None, "slot_filled": False,
                    "original_input": ctx.original_input}

        if len(matching) > 1:
            return {"clarification_request": (
                f"'{user_input}' coincide con un profesor y con un grupo. "
                f"Escribe 'profesor {user_input}' o 'grupo {user_input}' (o 'cancelar').")}

        # Sin coincidencias: mantenemos el contexto y repetimos la pregunta
        return {"clarification_request": (
            f"No encontré a '{user_input}' entre los profesores ni los grupos. "
            f"{ctx.system_question} (o escribe 'cancelar')")}

    def node_grounder(self, state: ConversationState) -> Dict[str, Any]:
        """Nodo 2: Vincula entidades o resuelve ambigüedades"""
        logger.info("[NODO] Grounder")
        
        # Si hay una clarificación de entidad pendiente
        if state.get("pending_clarification"):
            ctx = state["pending_clarification"]
            user_response = state["user_input"]
            
            # Permitimos cancelar ()
            if is_cancel_command(user_response):
                return {"pending_clarification": None, "clarification_request": None, "errors": ["Operación cancelada."]}
            
            # si el usuario eligió una opción del menú usamos
            # directamente su ID. De otra forma, lo vinculamos de nuevo.
            raw_constraint_dict = dict(ctx.raw_constraint)
            raw_constraint_dict[ctx.ambiguous_field] = ctx.options.get(user_response.strip(), user_response)
            
            # Reinstanciamos la restricción usando el registro de esquemas
            from src.infrastructure.llm_interpreter import SCHEMA_REGISTRY
            base_schema = SCHEMA_REGISTRY.get(raw_constraint_dict.get("type"))
            if base_schema is None:
                return {"pending_clarification": None, "clarification_request": None,
                        "errors": [f"Tipo de restricción desconocido: '{raw_constraint_dict.get('type')}'."]}
            raw_constraint = base_schema.model_validate(raw_constraint_dict)
            
            # Conservamos la frase que originó el diálogo 
            original_input = ctx.original_input
            # Limpiamos el contexto de clarificación y dejamos la frase original en el estado:
            # si ahora el Validador pide un dato faltante, debe usar esta frase.
            state_update = {"pending_clarification": None, "clarification_request": None,
                            "original_input": original_input}
        else:
            # Caso normal: Tomamos la última restricción extraída por el intérprete
            if not state.get("extracted_constraints"):
                return {}
            raw_constraint = state["extracted_constraints"][-1]
            original_input = self._original_input(state)
            ctx = None
            state_update = {}
        
        try:
            # Ejecutamos el algoritmo de vinculación
            grounded_constraint = self.grounder.ground_constraint(raw_constraint)
            # Actualizamos la lista con la restricción vincuada
            state_update["extracted_constraints"] = [grounded_constraint]
            return state_update
        
        except AmbiguousEntityError as e:
            # Si hay ambiguedad, creamos el contexto de clarificación
            new_ctx = ClarificationContext(
                original_input=original_input,
                raw_constraint=raw_constraint.model_dump(),
                ambiguous_field=e.entity_type,
                candidates=e.candidates,
                options=e.options
            )
            # Formulamos la petición para el usuario
            request_msg = f"Encontré varias opciones para '{e.raw_value}': {', '.join(e.candidates)}. ¿A cuál te refieres?"
            return {"pending_clarification": new_ctx, "clarification_request": request_msg}
            
        except EntityNotFoundError as e:
            # Si la respuesta a una aclaración no coincide con ninguna opción,
            # mantenemos el contexto y volvemos a preguntar indicando cómo salir.
            if ctx is not None and e.entity_type == ctx.ambiguous_field:
                retry_msg = (
                    f"No reconocí '{e.raw_value}'. Elige una de estas opciones: "
                    f"{', '.join(ctx.candidates)}, o escribe 'cancelar'."
                )
                return {"clarification_request": retry_msg}
            # En cualquier otro caso, cerramos el sub-diálogo (si lo había) y reportamos el error
            return {**state_update, "errors": [f"No pude encontrar a '{e.raw_value}' en la base de datos de la escuela."]}



    @staticmethod
    def _original_input(state: ConversationState) -> str:
        """
        Frase con la que el usuario empezó la restricción en curso.
        Si este turno retoma un sub-diálogo, es la que trae el estado; si no, es la del turno.
        """
        return state.get("original_input") or state["user_input"]


    def node_validator(self, state: ConversationState) -> Dict[str, Any]:
        """Nodo 3: Valida restricción."""
        logger.info("[NODO] Validator")
        constraint = state["extracted_constraints"][-1]
        
        try:
            # Ejecutamos las validaciones 
            # Si el dato se completó respondiendo a una pregunta, no se vuelve a preguntar
            # por el momento: un tiempo vacío se acepta como "toda la semana".
            valid_constraint = self.validator.validate_constraint(
                constraint, allow_whole_week=bool(state.get("slot_filled"))
            )
            return {"extracted_constraints": [valid_constraint]}
            
        except SemanticValidationError as e:
            # Capturamos errores (ej. "El lunes no es lectivo")
            return {"errors": [str(e)]}
            
        except IncompleteSlotError as e:
            # Capturamos la falta de campos obligatorios
            request_msg = (
                "Para registrar esta restricción, necesito que me indiques "
                f"{describe_missing_fields(e.missing_fields, e.alternatives)}."
            )
            
            # Creamos el contexto de Slot-Filling para el próximo turno
            ctx = MissingSlotContext(
                constraint_type=e.constraint_type,
                missing_fields=e.missing_fields,
                partial_json=e.partial_json,
                original_input=self._original_input(state),
                system_question=request_msg,
                # Indica si basta con uno de los campos (ej. profesor o grupo)
                alternatives=e.alternatives
            )
            return {
                "pending_missing_slots": ctx,
                "clarification_request": request_msg
            }

    def node_store(self, state: ConversationState) -> Dict[str, Any]:
        """ Almacena la restricción validada en el estado global."""
        logger.info("[NODO] Store")
        constraint = state["extracted_constraints"][-1]
        # Añadimos la restricción al repositorio
        result = self.system_state.repository.add_constraint(constraint)
        if result.status == "duplicate":
            return {"system_response": f"La restricción de tipo '{constraint.type}' ya estaba registrada."}
        if result.status == "replaced":
            # Informamos qué valores cambiaron para que el usuario sepa que se actualizó
            return {"system_response": (
                f"Actualicé una restricción de tipo '{constraint.type}' que ya existía "
                f"({describe_changes(result.previous, constraint)})."
            )}
        return {"system_response": f"Restricción de tipo '{constraint.type}' guardada exitosamente."}


    def node_responder(self, state: ConversationState) -> Dict[str, Any]:
        """Genera la respuesta  en lenguaje natural."""
        logger.info("[NODO] Responder")
        # Extraemos los mensajes guardados en el estado
        # "or" evita que un valor None llegue al prompt como el texto "None"
        errors = " ".join(state.get("errors") or [])
        clarification = state.get("clarification_request") or ""
        success = state.get("system_response") or ""
        
        try:
            # Invocamos al LLM 
            chain = self.response_prompt | self.responder_llm
            response = chain.invoke({
                "errors": errors,
                "clarification": clarification,
                "success": success
            })
            # Retornamos el texto generado para mostrarlo al usuario
            return {"system_response": response.content}
        except Exception as e:
            logger.warning(f"Fallo del LLM al redactar la respuesta, se usa el texto base: {e}")
            return {"system_response": clarification or errors or success}


    def route_start(self, state: ConversationState) -> Literal["interpreter", "grounder"]:
        """Decide el primer nodo a ejecutar basado en el estado."""
        # Si estamos resolviendo una ambigüedad de entidad, vamos directo al Grounder
        if state.get("pending_clarification"):
            return "grounder"
        # Si estamos resolviendo Slot-Filling, vamos al Interpreter (para usar el LLM)
        if state.get("pending_missing_slots"):
            return "interpreter"
        # Por defecto, iniciamos en el Interpreter
        return "interpreter"

    def route_interpreter(self, state: ConversationState) -> Literal["grounder", "responder"]:
        """Rutea desde el Intérprete."""
        # Si hubo un error de comprensión, vamos al Responder para avisar al usuario
        if state.get("errors"):
            return "responder"
        # Si no se extrajo una restricción nueva (ej. se repitió una pregunta del  # slot-filling), no hay nada que vincular, respondemos directamente.
        if not state.get("extracted_constraints"):
            return "responder"
        # Si extrajo con éxito, pasamos al Grounder
        return "grounder"

    def route_grounder(self, state: ConversationState) -> Literal["validator", "responder"]:
        """Rutea desde el Grounder."""
        # Si hay ambigüedad (clarification_request) o error (no encontrado), vamos al Responder
        if state.get("clarification_request") or state.get("errors"):
            return "responder"
        # Si ancló con éxito, pasamos al Validador
        return "validator"

    def route_validator(self, state: ConversationState) -> Literal["store", "responder"]:
        """Rutea desde el Validador."""
        # Si hay error lógico o falta información , vamos al Responder
        if state.get("errors") or state.get("clarification_request"):
            return "responder"
        # Si es 100% válida, pasamos a guardarla
        return "store"


    def process_message(self, message: str, current_state: ConversationState = None) -> ConversationState:
        """Ejecuta un ciclo completo del grafo con el mensaje del usuario."""
        # Inicializamos el estado si es el primer 
        if current_state is None:
            current_state = {
                "user_input": message,
                "pending_clarification": None,
                "pending_missing_slots": None,
                "clarification_request": None,
                "extracted_constraints": [],
                "system_response": None,
                "errors": [],
                "slot_filled": False,
                "original_input": None
            }
        else:
            # Actualizamos el input y limpiamos las respuestas del turno anterior
            current_state["user_input"] = message
            current_state["system_response"] = None
            current_state["errors"] = []
            current_state["extracted_constraints"] = []
            current_state["slot_filled"] = False
            current_state["original_input"] = None

        # Ejecutamos el grafo
        final_state = self.graph.invoke(current_state)
        return final_state