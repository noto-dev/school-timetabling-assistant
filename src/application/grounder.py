# OK
import re
import unicodedata
from typing import Dict, List, Set, TypeVar
from pydantic import BaseModel
from rapidfuzz import fuzz, process
from src.application.state import KnowledgeBase
from src.application.exceptions import (
    EntityNotFoundError,
    AmbiguousEntityError,
    GroundingError,
)
from src.domain.constraints import ConstraintIR
from src.infrastructure.logger import get_logger

logger = get_logger(__name__)


# Definimos palabras que no aportan información suficiente
# para identificar una entidad del dominio escolar.
DOMAIN_STOP_WORDS = {
    "el",
    "la",
    "los",
    "las",
    "de",
    "del",
    "y",
    "en",
    "un",
    "una",
    "con",
    "profe",
    "profesor",
    "profesora",
    "docente",
    "maestro",
    "maestra",
    "grupo",
    "curso",
    "clase",
    "aula",
    "laboratorio",
    "materia",
    "asignatura",
    "ano",
    "anio",
    "division",
    "grado",
    "seccion",
}

ORDINAL_WORDS = {
    "primero": "1", "primer": "1", "primera": "1",
    "segundo": "2", "segunda": "2",
    "tercero": "3", "tercer": "3", "tercera": "3",
    "cuarto": "4", "cuarta": "4",
    "quinto": "5", "quinta": "5",
    "sexto": "6", "sexta": "6",
    "septimo": "7", "septima": "7", "setimo": "7", "setima": "7",
}

ORDINAL_SUFFIXES = {
    "o", "ro", "ra", "er", "era", "do", "da", "to", "ta",
    "mo", "ma", "vo", "va", "no", "na",
}

# Un número seguido de letras, como "5to", "5a" o "5toa".
NUMBER_WITH_LETTERS = re.compile(r"(\d+)([a-z]+)")

T = TypeVar("T", bound=BaseModel)

class EntityGrounder:
    """
    Motor de Entity Grounding.

    Su responsabilidad es transformar referencias textuales
    en identificadores concretos de la KnowledgeBase.
    La resolución se realiza en este orden de prioridad:
        1. Identificador exacto (ej. "T1"), usado al elegir una opción del menú.
        2. Coincidencia exacta del nombre normalizado (respeta el orden de las palabras).
        3. Coincidencia difusa por tokens (tolera errores de tipeo y orden).
        4. Relaciones conocidas del dominio escolar (ej. materia -> docente).
    """

    # --------------------------------------------------------
    # 3.1. CONSTRUCTOR
    # --------------------------------------------------------

    def __init__(
        self,
        knowledge_base: KnowledgeBase,
        similarity_threshold: float = 85,
    ):
        self.kb = knowledge_base
        self.similarity_threshold = similarity_threshold

    def _tokens(self, text: str) -> List[str]:
        """
        Normaliza una cadena y devuelve sus tokens relevantes EN ORDEN.
        Conservar el orden permite distinguir nombres como
        "1° 3°" y "3° 1°", y buscar nombres como frases contiguas.
        Los ordinales se llevan a su número, así las distintas formas de
        escribir un grupo producen los mismos tokens:
            "5to A", "5° A", "5A", "5toA", "quinto A", "5to año A" -> ["5", "a"]
        Ejemplo:
            "El profesor de Matemática de 1° 3°" -> ["matematicas", "1", "3"]
        """
        if not text:
            return []

        # Los indicadores de grado/ordinal ("°", "º", "ª") separan palabras.
        # Se reemplazan por espacios ANTES de eliminar caracteres no ASCII,
        # para que "1°3°" produzca ["1", "3"] y no ["13"].
        text = re.sub(r"[°ºª]", " ", text)

        # Eliminamos tildes: NFKD separa la letra de su acento
        # y la codificación ASCII descarta el acento.
        text = unicodedata.normalize("NFKD", text)
        text = text.encode("ASCII", "ignore").decode("utf-8")

        # Pasamos a minúsculas y dividimos en palabras, respetando el orden.
        tokens = re.findall(r"\w+", text.lower())

        # Llevamos los ordinales a su número ("5to" -> "5", "quinto" -> "5")
        # y separamos el número de la división ("5A" -> "5", "a").
        normalized = []
        for token in tokens:
            normalized.extend(self._normalize_ordinal(token))

        # Quitamos las palabras sin valor identificador.
        return [token for token in normalized if token not in DOMAIN_STOP_WORDS]

    def _normalize_ordinal(self, token: str) -> List[str]:
        """
        Lleva un ordinal a su número y separa la división pegada.

        Ejemplos:
            "quinto" -> ["5"]
            "5to"    -> ["5"]
            "5a"     -> ["5", "a"]   (quinto, división A)
            "5toa"   -> ["5", "a"]   (quinto, división A)
            "fisica" -> ["fisica"]   (no es un ordinal: queda igual)
        """
        if token in ORDINAL_WORDS:
            return [ORDINAL_WORDS[token]]

        match = NUMBER_WITH_LETTERS.fullmatch(token)
        if not match:
            return [token]

        number, letters = match.groups()

        # "5to", "1er", "5o": el número con su terminación de ordinal.
        if letters in ORDINAL_SUFFIXES:
            return [number]

        # "5a", "5b": el número con la letra de la división.
        if len(letters) == 1:
            return [number, letters]

        # "5toa", "1erb": terminación de ordinal seguida de la división.
        if letters[:-1] in ORDINAL_SUFFIXES:
            return [number, letters[-1]]

        # Otra combinación queda igual.
        return [token]

    def _normalize_text(self, text: str) -> Set[str]:
        """
        Devuelve los tokens relevantes como conjunto (sin orden).
        Ejemplo: "El profesor de Matemática" -> {"matematica"}
        """
        return set(self._tokens(text))


    def _tokens_match(self, a: str, b: str) -> bool:
        """Indica si dos tokens son suficientemente similares."""
        return fuzz.ratio(a, b) >= self.similarity_threshold

    def _is_fuzzy_subset(
        self,
        subset_tokens: Set[str],
        superset_tokens: Set[str],
    ) -> bool:
        """
        Comprueba si cada token de un conjunto tiene una  coincidencia suficientemente similar en otro conjunto.
        """
        if not subset_tokens or not superset_tokens:
            return False

        choices = list(superset_tokens)

        for token in subset_tokens:
            # Buscamos el token más parecido que supere el umbral.
            match = process.extractOne(
                token,
                choices,
                scorer=fuzz.ratio,
                score_cutoff=self.similarity_threshold,
            )
            if match is None:
                return False

        return True

    def _contains_phrase(self, phrase: List[str], text: List[str]) -> bool:
        """
        Comprueba si la secuencia "phrase" aparece de forma contigua y en el mismo orden dentro de "text" (comparando cada token de forma difusa).
        Ejemplo: 
            phrase = ["5to", "a"]
            text   = ["matematicas", "a", "manana", "5to", "b"]
            False: "5to" no va seguido de "a".
        """
        if not phrase or len(phrase) > len(text):
            return False
        
        for start in range(len(text) - len(phrase) + 1):
            window = text[start:start + len(phrase)]
            if all(self._tokens_match(p, w) for p, w in zip(phrase, window)):
                return True

        return False

    def _find_exact(self, raw_text: str, entities: List[T]) -> List[T]:
        """
        Devuelve las entidades cuyo nombre normalizado es idéntico  (mismo orden de tokens) al texto recibido.
        Si el usuario escribe o elige exactamente "1° 3°", no debe confundirse con "3° 1°".
        """
        target = self._tokens(raw_text)
        if not target:
            return []
        return [entity for entity in entities if self._tokens(entity.name) == target]

    def _find_matches(
        self,
        raw_text: str,
        entities: List[T],
    ) -> List[T]:
        """
        Busca entidades cuyo nombre contiene los tokens del texto.
        tokens del texto ⊆ tokens de la entidad (sin orden).
        Ejemplo: Usuario "Juan" -> Entidad "Juan Pérez": coincidencia.
        """
        exact = self._find_exact(raw_text, entities)
        if exact:
            return exact

        target_tokens = self._normalize_text(raw_text)
        if not target_tokens:
            return []

        return [
            entity
            for entity in entities
            if self._is_fuzzy_subset(target_tokens, self._normalize_text(entity.name))
        ]

    def _find_mentions(
        self,
        raw_text: str,
        entities: List[T],
    ) -> List[T]:
        """
        Detecta entidades mencionadas dentro de una frase más larga.
        El nombre de la entidad debe aparecer como frase
        contigua y ordenada dentro del texto del usuario.

        Ejemplo: "Quiero modificar Historia de 5to B" -> "Historia", "5to B"
            (pero NO "5to A", aunque la frase contenga la palabra "a").
        """
        text_tokens = self._tokens(raw_text)
        if not text_tokens:
            return []

        return [
            entity
            for entity in entities
            if self._contains_phrase(self._tokens(entity.name), text_tokens)
        ]

    # ========================================================
    # 7. ETIQUETAS PARA LA DESAMBIGUACIÓN
    # ========================================================
    @staticmethod
    def _unique_options(pairs: List[tuple]) -> Dict[str, str]:
        """
        Construye un mapa etiqueta -> ID garantizando etiquetas únicas.
        Si dos candidatos tienen la misma etiqueta (ej. dos docentes llamados igual), se les agrega su ID: "Juan Pérez [T1]".
        """
        labels = [label for label, _ in pairs]
        options: Dict[str, str] = {}
        for label, entity_id in pairs:
            if labels.count(label) > 1:
                label = f"{label} [{entity_id}]"
            options[label] = entity_id
        return options

    def _raise_ambiguous(self, field: str, raw_value: str, pairs: List[tuple]) -> None:
        """Lanza AmbiguousEntityError con etiquetas únicas y su mapa a IDs."""
        options = self._unique_options(pairs)
        raise AmbiguousEntityError(field, raw_value, list(options.keys()), options)

    def _course_label(self, course) -> str:
        """Etiqueta legible de un curso: 'Materia de Grupo (Docente)'."""
        subject = next((s.name for s in self.kb.subjects if s.id == course.subject_id), "Materia")
        group = next((g.name for g in self.kb.groups if g.id == course.group_id), "Grupo")
        teacher = next((t.name for t in self.kb.teachers if t.id == course.teacher_id), "Docente")
        return f"{subject} de {group} ({teacher})"
   
    def _ground_simple(self, field: str, raw_value: str, entities: List[T]) -> str:
        """
        Vinculación para entidades identificadas solo por su nombre (grupos y asignaturas).
        """
        # Si ya es un ID válido (ej. elegido desde el menú), no hay nada que resolver.
        if any(entity.id == raw_value for entity in entities):
            return raw_value
 
        matches = self._find_matches(raw_value, entities)

        if len(matches) == 1:
            return matches[0].id

        if len(matches) > 1:
            self._raise_ambiguous(field, raw_value, [(e.name, e.id) for e in matches])

        raise EntityNotFoundError(field, raw_value)

    def ground_teacher(self, raw_value: str) -> str:
        """
        Resuelve una referencia textual a un docente.
        1. Búsqueda directa por nombre del docente.
        2. Búsqueda relacional mediante los cursos: materia y/o grupo mencionados ("el profe de Matemática", "el profe de Matemática de 5to A").
        3. Docente mencionado dentro de una frase más larga ("Alan Turing de Programación").
        """
        # Identificador exacto.
        if any(teacher.id == raw_value for teacher in self.kb.teachers):
            return raw_value
        # Búsqueda directa.

        matches = self._find_matches(raw_value, self.kb.teachers)

        if len(matches) == 1:
            return matches[0].id

        if len(matches) > 1:
            self._raise_ambiguous("teacher_id", raw_value, [(t.name, t.id) for t in matches])

        # 2. Búsqueda relacional por cursos y asignatura.
        mentioned_subjects = {s.id for s in self._find_mentions(raw_value, self.kb.subjects)}
        mentioned_groups = {g.id for g in self._find_mentions(raw_value, self.kb.groups)}

        if mentioned_subjects or mentioned_groups:
            teachers_for_courses = { # filtramos curso con asignatura
                course.teacher_id
                for course in self.kb.courses
                if (not mentioned_subjects or course.subject_id in mentioned_subjects)
                and (not mentioned_groups or course.group_id in mentioned_groups)
            }

            if len(teachers_for_courses) == 1:
                teacher_id = next(iter(teachers_for_courses))
                logger.info(f"Vinculación exitosa: '{raw_value}' -> {teacher_id}")
                return teacher_id

            if len(teachers_for_courses) > 1:
                self._raise_ambiguous(
                    "teacher_id",
                    raw_value,
                    [(t.name, t.id) for t in self.kb.teachers if t.id in teachers_for_courses],
                )
        # 3. Docente mencionado dentro de una frase más extensa.
        mentions = self._find_mentions(raw_value, self.kb.teachers)
        if len(mentions) == 1:
            return mentions[0].id
        if len(mentions) > 1:
            self._raise_ambiguous("teacher_id", raw_value, [(t.name, t.id) for t in mentions])
        raise EntityNotFoundError("teacher_id", raw_value)

    def names_entity(self, field_name: str, raw_value: str) -> bool:
        """
        Indica si el texto nombra directamente a un profesor o grupo (por ID o por nombre),
        sin búsquedas relacionales. 
        """
        entities = self.kb.teachers if field_name == "teacher_id" else self.kb.groups
        if any(entity.id == raw_value for entity in entities):
            return True
        return bool(self._find_matches(raw_value, entities) or self._find_mentions(raw_value, entities))

    def ground_group(self, raw_value: str) -> str:
        """Resuelve una referencia textual a un grupo de estudiantes."""
        return self._ground_simple("group_id", raw_value, self.kb.groups)

    def ground_subject(self, raw_value: str) -> str:
        """Resuelve una referencia textual a una asignatura."""
        return self._ground_simple("subject_id", raw_value, self.kb.subjects)

    def ground_course(self, raw_value: str) -> str:
        """
        Resuelve una referencia textual a un curso.
        Un curso está determinado por la combinación de asignatura,
        docente y grupo. Se detectan las entidades mencionadas en la
        frase y se usan sus relaciones para filtrar los cursos.
        """
        # Identificador exacto (ej. elegido desde el menú).
        if any(course.id == raw_value for course in self.kb.courses):
            return raw_value

        matched_subjects = self._find_mentions(raw_value, self.kb.subjects)
        matched_teachers = self._find_mentions(raw_value, self.kb.teachers)
        matched_groups = self._find_mentions(raw_value, self.kb.groups)

        if not (matched_subjects or matched_teachers or matched_groups):
            raise EntityNotFoundError("course_id", raw_value)

        # Filtramos progresivamente por cada tipo de entidad detectada.
        possible_courses = self.kb.courses

        if matched_subjects:
            valid_ids = {subject.id for subject in matched_subjects}
            possible_courses = [c for c in possible_courses if c.subject_id in valid_ids]

        if matched_teachers:
            valid_ids = {teacher.id for teacher in matched_teachers}
            possible_courses = [c for c in possible_courses if c.teacher_id in valid_ids]

        if matched_groups:
            valid_ids = {group.id for group in matched_groups}
            possible_courses = [c for c in possible_courses if c.group_id in valid_ids]

        if len(possible_courses) == 1:
            course_id = possible_courses[0].id
            logger.info(f"Anclaje de curso exitoso: '{raw_value}' -> {course_id}")
            return course_id

        if len(possible_courses) > 1:
            self._raise_ambiguous(
                "course_id",
                raw_value,
                [(self._course_label(c), c.id) for c in possible_courses],
            )

        raise EntityNotFoundError("course_id", raw_value)

    def ground_constraint(
        self,
        constraint: ConstraintIR,
    ) -> ConstraintIR:
        """
        Recibe una ConstraintIR con referencias textuales y devuelve
        una copia con los identificadores resueltos.
        Ejemplo:  teacher_id = "Juan Pérez"  ->  teacher_id = "T-01"
        """
        update_data = {}
        
        constraint_data = constraint.model_dump(exclude_none=True)

        for field_name, raw_value in constraint_data.items():
            if not isinstance(raw_value, str):
                continue
            try:
                if field_name == "teacher_id":
                    update_data[field_name] = self.ground_teacher(raw_value)

                elif field_name == "group_id":
                    update_data[field_name] = self.ground_group(raw_value)

                elif field_name == "subject_id":
                    update_data[field_name] = self.ground_subject(raw_value)

                elif field_name in {"course_id", "course_id_1", "course_id_2"}:
                    update_data[field_name] = self.ground_course(raw_value)

            except AmbiguousEntityError as e:
                logger.warning(f"Ambigüedad en el campo '{field_name}': {raw_value}")
                raise AmbiguousEntityError(field_name, e.raw_value, e.candidates, e.options) from e

            except EntityNotFoundError as e:
                logger.warning(f"Fallo la vinculación en el campo  '{field_name}': {raw_value}")
                raise EntityNotFoundError(field_name, e.raw_value) from e

        return constraint.model_copy(update=update_data)
