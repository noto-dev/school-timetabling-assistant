# OK
from typing import List, Dict, Tuple, Any, Callable, Optional
import threading
from ortools.sat.python import cp_model
from pydantic import BaseModel
from src.application.state import SystemState
from src.domain.entities import LessonId, TeacherId, StudentGroupId, CourseId
from src.domain.math_constraints import (
    MathConstraint, MathUnavailability, MathMinDaysBetweenLessons, MathMaxBlocksPerDay,
    MathSynchronizedLessons, MathPreassignedTimeslot, MathAvoidGaps, MathCompactDays,
    MathTimePreference, MathMaxConsecutiveWork
)
from src.infrastructure.logger import get_logger
logger = get_logger(__name__)

class Assignment(BaseModel):
    """Representa una lección asignada en el horario final."""
    lesson_id: str
    day_index: int
    start_block: int
    duration: int

class SolverResult(BaseModel):
    """Encapsula el resultado de la ejecución del motor matemático."""
    status: str  # OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN, INVALID_DATA
    assignments: List[Assignment] = []
    objective_value: float = 0.0
    # Unsat Core: Lista de restricciones que causaron la infactibilidad
    conflicting_constraints: List[str] = []
    # Unsat Core: posición (desde 0) de cada restricción en conflicto en la lista de origen
    conflicting_indices: List[int] = []
    # Problemas de los datos base que impiden construir el modelo (status INVALID_DATA)
    data_problems: List[str] = []

class TimetablingSolver:
    def __init__(
        self,
        state: SystemState,
        math_constraints: List[MathConstraint],
        source_indices: Optional[List[int]] = None,
    ):
        self.state = state
        self.math_constraints = math_constraints
        
        # Posición de origen de cada restricción matemática (por defecto, su propia posición).
        # Sirve para informar el núcleo de conflicto con la numeración del repositorio.
        if source_indices is None:
            source_indices = list(range(len(math_constraints)))
        if len(source_indices) != len(math_constraints):
            raise ValueError("source_indices debe tener una posición por cada restricción matemática.")
        self.source_indices = source_indices
        
        # Instanciamos el modelo matemático vacío
        self.model = cp_model.CpModel()
        # D: Dimensión temporal de días (ej. 5 para Lunes a Viernes)
        self.D = len(state.school.working_days)
        # T: Dimensión temporal de bloques por día (ej. 6 bloques diarios)
        self.T = state.school.blocks_per_day

        # starts[(lesson, day, block)] == 1 si la lección INICIA exactamente en esa coordenada
        self.starts: Dict[Tuple[LessonId, int, int], cp_model.IntVar] = {}
        # active[(lesson, day, block)] == 1 si la lección se está DICTANDO en esa coordenada
        self.active: Dict[Tuple[LessonId, int, int], cp_model.IntVar] = {}
        
        # Variables Centradas en el Recurso 
        self.teacher_active: Dict[Tuple[TeacherId, int, int], cp_model.IntVar] = {}
        self.group_active: Dict[Tuple[StudentGroupId, int, int], cp_model.IntVar] = {}
        
        # assumption_vars: Controlan las restricciones duras para extraer el Unsat Core
        self.assumption_vars: List[cp_model.IntVar] = []
        self.assumption_names: Dict[int, str] = {}
        # Posición de origen de la restricción que controla cada literal (índice del literal -> posición)
        self.assumption_sources: Dict[int, int] = {}

        # objective_terms: Acumula las penalizaciones de las restricciones blandas
        self.objective_terms: List[cp_model.IntVar] = []

    def _create_variables(self):
        """
        Construye el espacio de búsqueda. 
        """
        for lesson in self.state.knowledge_base.lessons:
            l_id = lesson.id
            dur = lesson.duration

            for d in range(self.D):
                for t in range(self.T):
                    # Poda del árbol de búsqueda: Si la lección inicia en 't', debe caber en el día.
                    if t + dur <= self.T:
                        self.starts[(l_id, d, t)] = self.model.NewBoolVar(f'start_{l_id}_d{d}_t{t}')
                    else:
                        # Si se sale de los límites, forzamos la variable a 0 (constante)
                        self.starts[(l_id, d, t)] = self.model.NewConstant(0)
            
            # RESTRICCIÓN ESTRUCTURAL: Toda lección debe iniciar EXACTAMENTE UNA VEZ en la semana.
            self.model.AddExactlyOne(self.starts[(l_id, d, t)] for d in range(self.D) for t in range(self.T))
            
            for d in range(self.D):
                for t in range(self.T):
                    self.active[(l_id, d, t)] = self.model.NewBoolVar(f'active_{l_id}_d{d}_t{t}')
                    
                    # LÓGICA DE CONTIGÜIDAD: Una lección está activa en 't' si inició en un bloque 't-k'
                    # tal que la distancia 'k' sea menor a su duración.
                    valid_starts = [self.starts[(l_id, d, t - k)] for k in range(dur) if t - k >= 0]
                    
                    # Como AddExactlyOne garantiza un solo inicio, la suma de valid_starts será 0 o 1.
                    self.model.Add(self.active[(l_id, d, t)] == sum(valid_starts))

        # Mapeo  de cursos a lecciones para optimizar la creación de variables
        course_to_lessons = {c.id: [l.id for l in self.state.knowledge_base.lessons if l.course_id == c.id] 
                             for c in self.state.knowledge_base.courses}

        # Variables de Profesores
        for teacher in self.state.knowledge_base.teachers:
            # Extraemos todas las lecciones que dicta este profesor
            t_lessons = [l for c in self.state.knowledge_base.courses if c.teacher_id == teacher.id for l in course_to_lessons[c.id]]
            
            for d in range(self.D):
                for t in range(self.T):
                    self.teacher_active[(teacher.id, d, t)] = self.model.NewBoolVar(f't_act_{teacher.id}_d{d}_t{t}')
                    # RESTRICCIÓN DE NO-SOLAPAMIENTO:
                    # Al igualar una variable booleana (0 o 1) a la suma de actividades de sus lecciones,
                    # forzamos matemáticamente que la suma sea <= 1. El profesor no puede dar 2 clases a la vez.
                    self.model.Add(self.teacher_active[(teacher.id, d, t)] == sum(self.active[(l, d, t)] for l in t_lessons))

        # Variables de Grupos (Misma lógica de no-solapamiento)
        for group in self.state.knowledge_base.groups:
            g_lessons = [l for c in self.state.knowledge_base.courses if c.group_id == group.id for l in course_to_lessons[c.id]]
            for d in range(self.D):
                for t in range(self.T):
                    self.group_active[(group.id, d, t)] = self.model.NewBoolVar(f'g_act_{group.id}_d{d}_t{t}')
                    self.model.Add(self.group_active[(group.id, d, t)] == sum(self.active[(l, d, t)] for l in g_lessons))

    def _apply_domain_constraints(self):
        """
        Traduce las restricciones matemáticas a ecuaciones de CP-SAT.
        Implementa extracción de Unsat Core para restricciones duras y 
        penalizaciones lineales para restricciones blandas.
        """
        course_to_lessons = {c.id: [l.id for l in self.state.knowledge_base.lessons if l.course_id == c.id] 
                             for c in self.state.knowledge_base.courses}

        for idx, constraint in enumerate(self.math_constraints):
            
            # ==========================================
            # RESTRICCIONES DURAS (HARD CONSTRAINTS)
            # ==========================================
            if isinstance(constraint, (MathUnavailability, MathPreassignedTimeslot, MathSynchronizedLessons, MathMinDaysBetweenLessons, MathMaxBlocksPerDay)):
                
                # VARIABLE DE ASUNCIÓN: Permite al solver apagar la restricción si el modelo es infactible,
                # revelando así qué restricción causó el conflicto (Unsat Core).
                assumption_var = self.model.NewBoolVar(f'assumption_hard_{idx}')
                self.assumption_vars.append(assumption_var)
                source = self.source_indices[idx]
                self.assumption_sources[assumption_var.Index()] = source
                # La posición se muestra desde 1, igual que en /state
                self.assumption_names[assumption_var.Index()] = f"{type(constraint).__name__} (restricción {source + 1})"
                
                match constraint:
                    case MathUnavailability():
                        for (d, t) in constraint.coordinates:
                            if constraint.teacher_id:
                                # Forzamos inactividad. OnlyEnforceIf aplica la restricción SOLO si assumption_var == 1
                                self.model.Add(self.teacher_active[(constraint.teacher_id, d, t)] == 0).OnlyEnforceIf(assumption_var)
                            if constraint.group_id:
                                self.model.Add(self.group_active[(constraint.group_id, d, t)] == 0).OnlyEnforceIf(assumption_var)

                    case MathPreassignedTimeslot():
                        lessons = course_to_lessons[constraint.course_id]
                        if lessons:
                            # Extraemos las variables de inicio de todas las lecciones del curso en la coordenada exacta
                            starts_at_coord = [self.starts[(l, constraint.day_index, constraint.block_index)] for l in lessons]
                            # El solver DEBE elegir exactamente UNA lección de este curso para iniciar aquí
                            self.model.Add(sum(starts_at_coord) == 1).OnlyEnforceIf(assumption_var)
                        else:
                            # Si el curso no tiene lecciones, es lógicamente imposible. Forzamos infactibilidad.
                            self.model.AddBoolOr([assumption_var.Not()])

                    case MathSynchronizedLessons():
                        lessons_obj_1 = [l for l in self.state.knowledge_base.lessons if l.course_id == constraint.course_id_1]
                        lessons_obj_2 = [l for l in self.state.knowledge_base.lessons if l.course_id == constraint.course_id_2]
                        
                        # Ordenamos por duración para emparejar lecciones isomorfas (ej. la doble con la doble)
                        lessons_obj_1.sort(key=lambda x: x.duration)
                        lessons_obj_2.sort(key=lambda x: x.duration)
                        
                        for l1_obj, l2_obj in zip(lessons_obj_1, lessons_obj_2):
                            l1_id, l2_id = l1_obj.id, l2_obj.id
                            for d in range(self.D):
                                for t in range(self.T):
                                    # Equivalencia : L1 inicia en (d,t) SSI L2 inicia en (d,t)
                                    self.model.Add(self.starts[(l1_id, d, t)] == self.starts[(l2_id, d, t)]).OnlyEnforceIf(assumption_var)

                    case MathMinDaysBetweenLessons():
                        lessons = course_to_lessons[constraint.course_id]
                        if not lessons:
                            continue
                            
                        day_active_vars = []
                        for d in range(self.D):
                            # Variable que vale 1 si el curso se dicta en el día 'd'
                            day_active = self.model.NewBoolVar(f'course_{constraint.course_id}_day_{d}')
                            day_active_vars.append(day_active)
                            
                            starts_in_day = [self.starts[(l, d, t)] for l in lessons for t in range(self.T)]
                            # day_active es el máximo  de los inicios (OR)
                            self.model.AddMaxEquality(day_active, starts_in_day)
                            
                            #  Forzamos que el curso se dicte máximo 1 vez por día.
                            # Si no, el solver agruparía todas las lecciones el mismo día para evadir la separación.
                            self.model.Add(sum(starts_in_day) <= 1).OnlyEnforceIf(assumption_var)
                            
                        for d in range(self.D):
                            for offset in range(1, constraint.min_days):
                                if d + offset < self.D:
                                    # Implicación : Si se dicta hoy, NO puede dictarse en los días de descanso
                                    self.model.AddImplication(day_active_vars[d], day_active_vars[d+offset].Not()).OnlyEnforceIf(assumption_var)

                    case MathMaxBlocksPerDay():
                        for d in range(self.D):
                            if constraint.teacher_id:
                                # La suma de bloques activos en el día debe ser <= al límite
                                self.model.Add(sum(self.teacher_active[(constraint.teacher_id, d, t)] for t in range(self.T)) <= constraint.max_blocks).OnlyEnforceIf(assumption_var)
                            if constraint.group_id:
                                self.model.Add(sum(self.group_active[(constraint.group_id, d, t)] for t in range(self.T)) <= constraint.max_blocks).OnlyEnforceIf(assumption_var)

            # ==========================================
            # RESTRICCIONES BLANDAS (SOFT CONSTRAINTS)
            # ==========================================
            # No usan asunciones. Suman variables enteras a la función objetivo.
            else:
                match constraint:
                    case MathTimePreference():
                        # Lecciones de la materia (solo aplica a preferencias por materia)
                        subject_lessons = [] if constraint.teacher_id else [    #todas las lecciones que dicta ese docente     
                            l for c in self.state.knowledge_base.courses
                            if c.subject_id == constraint.subject_id for l in course_to_lessons[c.id]
                        ]
                        # Sin lecciones la preferencia no tiene efecto. Además, AddMaxEquality
                        # con una lista vacía vuelve el modelo infactible, así que la omitimos.
                        if not constraint.teacher_id and not subject_lessons:
                            logger.warning(f"Preferencia omitida: la materia '{constraint.subject_id}' no tiene lecciones.")
                            continue

                        for (d, t) in constraint.coordinates:
                            penalty = self.model.NewIntVar(0, constraint.weight, f'pref_pen_{idx}_{d}_{t}')
                            
                            if constraint.teacher_id:
                                var_active = self.teacher_active[(constraint.teacher_id, d, t)]
                            else:
                                # Agrupamos la actividad de todas las lecciones de la materia
                                var_active = self.model.NewBoolVar(f'subj_act_{idx}_{d}_{t}')
                                self.model.AddMaxEquality(var_active, [self.active[(l, d, t)] for l in subject_lessons])

                            if constraint.preference == "avoid":
                                # Penaliza si está activo: penalty = var_active * weight
                                self.model.Add(penalty == var_active * constraint.weight)
                            else:
                                # Penaliza si NO está activo
                                not_active = self.model.NewBoolVar(f'not_act_{idx}_{d}_{t}')
                                self.model.Add(not_active == 1 - var_active)
                                self.model.Add(penalty == not_active * constraint.weight)
                            
                            self.objective_terms.append(penalty)

                    case MathMaxConsecutiveWork():
                        # TÉCNICA: Ventana Deslizante 
                        W = constraint.max_consecutive_blocks + 1
                        for d in range(self.D):
                            for t in range(self.T - W + 1):
                                # Sumamos la actividad dentro de la ventana
                                window_sum = sum(self.teacher_active[(constraint.teacher_id, d, t + k)] for k in range(W))
                                
                                violation = self.model.NewBoolVar(f'cons_viol_{idx}_{d}_{t}')
                                # Si la suma alcanza W, hay violación (trabajó todos los bloques de la ventana)
                                self.model.Add(window_sum == W).OnlyEnforceIf(violation)
                                self.model.Add(window_sum < W).OnlyEnforceIf(violation.Not())
                                
                                penalty = self.model.NewIntVar(0, constraint.weight, f'cons_pen_{idx}_{d}_{t}')
                                self.model.Add(penalty == violation * constraint.weight)
                                self.objective_terms.append(penalty)

                    case MathAvoidGaps():
                        #Se penalizan los huecos de cada sujeto indicado.
                        if constraint.teacher_id:
                            self._add_gap_penalty(self.teacher_active, constraint.teacher_id,
                                                  constraint.weight, f"{idx}_t")
                        if constraint.group_id:
                            self._add_gap_penalty(self.group_active, constraint.group_id,
                                                  constraint.weight, f"{idx}_g")

                    case MathCompactDays():
                        for d in range(self.D):
                            is_working = self.model.NewBoolVar(f'comp_work_{idx}_{d}')
                            self.model.AddMaxEquality(is_working, [self.teacher_active[(constraint.teacher_id, d, t)] for t in range(self.T)])
                            
                            # Penalizamos cada día que el profesor deba asistir a la escuela
                            penalty = self.model.NewIntVar(0, constraint.weight, f'comp_pen_{idx}_{d}')
                            self.model.Add(penalty == is_working * constraint.weight)
                            self.objective_terms.append(penalty)

    def _add_gap_penalty(self, active: Dict[Tuple[str, int, int], Any], subject_id: str,
                         weight: int, tag: str) -> None:
        """
        Penaliza los huecos (ventanas libres entre clases del mismo día) de un profesor o grupo.
        'active' es teacher_active o group_active, ambos usan(id, día, bloque).
        Idea: si un día tiene N tramos de clases seguidas, tiene N - 1 huecos.
        """
        for d in range(self.D):
            # Un tramo empieza en t si hay clase en t y no la había en t-1.
            # En el bloque 0, empieza un tramo si hay clase.
            tramos = [active[(subject_id, d, 0)]]
            for t in range(1, self.T):
                empieza = self.model.NewBoolVar(f'tramo_{tag}_{d}_{t}')
                self.model.Add(empieza >= active[(subject_id, d, t)] - active[(subject_id, d, t - 1)])
                tramos.append(empieza)

            # huecos >= tramos - 1, y como mínimo 0 (así un día sin clases no da -1).
            # Como el solver minimiza, nunca le conviene que valga más de lo necesario.
            huecos = self.model.NewIntVar(0, self.T, f'huecos_{tag}_{d}')
            self.model.Add(huecos >= sum(tramos) - 1)
            self.objective_terms.append(huecos * weight)

    def _check_base_data(self) -> List[str]:
        """
        Detecta datos base que harían el modelo imposible sin que ninguna restricción
        del usuario sea la culpable (y, por lo tanto, sin núcleo de conflicto que mostrar).
        Complementa la validación de SystemState, que no cubre los datos modificados en memoria.
        """
        problems = []
        if self.D == 0:
            problems.append("La escuela no tiene días lectivos.")
        for lesson in self.state.knowledge_base.lessons:
            if lesson.duration > self.T:
                problems.append(
                    f"La lección {lesson.id} dura {lesson.duration} bloques, pero el día tiene {self.T}."
                )
        return problems

    def solve(self, time_limit_seconds: float = 10.0) -> SolverResult:
        """Orquesta la resolución y extrae los resultados."""
        # Comprobamos los datos base antes de construir el modelo: así el usuario recibe
        # el motivo concreto en lugar de un INFEASIBLE sin explicación.
        data_problems = self._check_base_data()
        if data_problems:
            logger.warning(f"Datos base inválidos: {data_problems}")
            return SolverResult(status="INVALID_DATA", data_problems=data_problems)

        logger.info("Construyendo modelo CP-SAT...")
        
        self._create_variables()
        self._apply_domain_constraints()
        
        # Función Objetivo: Minimizar la suma de todas las penalizaciones blandas
        if self.objective_terms:
            self.model.Minimize(sum(self.objective_terms))

        # Inyectamos las asunciones al modelo
        if self.assumption_vars:
            self.model.AddAssumptions(self.assumption_vars)

        solver = cp_model.CpSolver()
        # Límite de tiempo para garantizar respuesta en problemas NP-Hard
        solver.parameters.max_time_in_seconds = time_limit_seconds
        
        logger.info("Iniciando resolución...")
        # Ejecutamos el solver en un hilo secundario. C
        outcome: Dict[str, Any] = {}
        worker = threading.Thread(target=lambda: outcome.update(status=solver.Solve(self.model)), daemon=True)
        worker.start()
        try:
            while worker.is_alive():
                worker.join(timeout=0.1)
        except KeyboardInterrupt:
            solver.StopSearch()
            worker.join()
            raise
        status = outcome["status"]
        
        result = SolverResult(status=solver.StatusName(status))
        
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            result.objective_value = solver.ObjectiveValue()
            # Reconstruimos el horario leyendo las variables de inicio
            for lesson in self.state.knowledge_base.lessons:
                l_id = lesson.id
                for d in range(self.D):
                    for t in range(self.T):
                        if solver.Value(self.starts[(l_id, d, t)]) == 1:
                            result.assignments.append(Assignment(
                                lesson_id=l_id, day_index=d, start_block=t, duration=lesson.duration
                            ))
            logger.info(f"Solución encontrada. Penalización total: {result.objective_value}")
            
        elif status == cp_model.INFEASIBLE:
            # Extracción del Unsat Core
            core_indices = solver.SufficientAssumptionsForInfeasibility()
            result.conflicting_constraints = [self.assumption_names[idx] for idx in core_indices]
            result.conflicting_indices = sorted(self.assumption_sources[idx] for idx in core_indices)
            logger.warning(f"Modelo INFACTIBLE. Núcleo de conflicto: {result.conflicting_constraints}")
            
        return result