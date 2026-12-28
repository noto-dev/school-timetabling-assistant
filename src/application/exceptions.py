
## OK
from typing import List, Dict, Any, Optional

class GroundingError(Exception):
    """Excepción base para errores de vinculación de entidades."""
    pass

class EntityNotFoundError(GroundingError):
    """Se lanza cuando no hay ninguna coincidencia en la Base de Conocimiento."""
    def __init__(self, entity_type: str, raw_value: str):
        # Guardamos el tipo de entidad (ej. 'teacher_id')
        self.entity_type = entity_type
        # Guardamos el valor crudo que falló (ej. 'Juan')
        self.raw_value = raw_value
        super().__init__(f"No se encontró la entidad '{entity_type}' para el valor: '{raw_value}'")


# Excepción cuando una cadena coincide con múltiples entidades
class AmbiguousEntityError(GroundingError):
    """Se lanza cuando una cadena coincide con múltiples entidades."""
    # Constructor que recibe el tipo, el valor, la lista de candidatos posibles
    # y, opcionalmente, el mapa etiqueta -> ID de cada candidato
    def __init__(
        self,
        entity_type: str,
        raw_value: str,
        candidates: List[str],
        options: Optional[Dict[str, str]] = None,
    ):
        # Guardamos el tipo de entidad (o el nombre del campo de la restricción)
        self.entity_type = entity_type
        # Guardamos el valor  ambiguo
        self.raw_value = raw_value
        # Guardamos la lista de candidatos que colisionaron
        self.candidates = candidates
        # Guardamos el  etiqueta -> ID para resolver la elección sin volver a vincular
        self.options = options or {}
        # Llamamos al constructor padre con el mensaje detallado
        super().__init__(f"Ambigüedad en '{entity_type}' ('{raw_value}'). Candidatos: {candidates}")


class ClassificationError(Exception):
    """El LLM no pudo clasificar el tipo de restricción de la frase."""
    def __init__(self, text: str, reason: str):
        # Frase del usuario que se intentaba clasificar
        self.text = text
        # Motivo del fallo
        self.reason = reason
        super().__init__(f"No se pudo clasificar la frase '{text}': {reason}")



class ExtractionError(Exception):
    """El LLM no pudo extraer los datos de una restricción ya clasificada."""
    def __init__(self, constraint_type: str, reason: str):
        # Tipo de restricción identificado en la Etapa 1
        self.constraint_type = constraint_type
        # Motivo  del fallo
        self.reason = reason
        super().__init__(f"No se pudieron extraer los datos de '{constraint_type}': {reason}")


class StateCompletionError(Exception):
    """El LLM no pudo completar la restricción a partir de la respuesta del usuario."""
    def __init__(self, constraint_type: str, reason: str):
        # Tipo de restricción que se intentaba completar
        self.constraint_type = constraint_type
        # Motivo del fallo 
        self.reason = reason
        super().__init__(f"No se pudo completar la restricción '{constraint_type}': {reason}")



class IncompleteSlotError(Exception):
    """Excepción lanzada cuando faltan campos obligatorios"""
    # Constructor que recibe el tipo de restricción, los campos faltantes y el JSON parcial
    def __init__(
        self,
        constraint_type: str,
        missing_fields: List[str],
        partial_json: Dict[str, Any],
        alternatives: bool = False,
    ):
        # Guardamos el tipo de restricción 
        self.constraint_type = constraint_type
        # Guardamos la lista de campos que faltan (ej. ['teacher_id'])
        self.missing_fields = missing_fields
        # True si basta con completar UNO de los campos (ej. profesor o grupo)
        self.alternatives = alternatives
        # Guardamos el JSON extraído hasta el momento para no perder el progreso
        self.partial_json = partial_json
        super().__init__(f"Faltan campos obligatorios {missing_fields} para la restricción '{constraint_type}'")