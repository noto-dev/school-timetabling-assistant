import sys
import json
import logging
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.syntax import Syntax
from rich import box
from rich.markup import escape
import questionary
from src.application.state import SystemState, ConversationState
from src.infrastructure.persistence import SystemStateRepository
from src.application.workflow import TimetablingWorkflow
from src.infrastructure.solver import TimetablingSolver
from src.application.domain_builder import DomainConstraintBuilder
from src.domain.entities import School, DayOfWeek, TimePeriod, Teacher, Subject, StudentGroup, Course, Lesson
from src.application.domain_builder import USE_CUSTOM_WEIGHTS
from src.application.labels import describe_constraint
from src.infrastructure.logger import set_console_level, LOG_FILE
CANCEL_OPTION = "Cancelar operación"
COMMANDS = [
    ("/solve", "generar horario"),
    ("/schedule", "ver horario"),
    ("/state", "ver restricciones"),
    ("/entities", "ver entidades"),
    ("/delete", "eliminar una restricción"),
    ("/clear", "borrar restricciones"),
    ("/debug", "modo debug"),
    ("/help", "ayuda"),
    ("/exit", "salir"),
]

class TimetablingCLI:
    """
    Interfaz de Línea de Comandos.
    """
    def __init__(self):
        self.console = Console()
        self.repo = SystemStateRepository()
        # Intentamos cargar el estado guardado previamente en el disco.
        try:
            self.state = self.repo.load()
        except Exception as e:
            self.console.print(
                f"[bold red]No se pudo cargar {self.repo.file_path}:[/bold red] {e}\n"
                "[yellow]Corrige el archivo o elimínalo para empezar con datos DEMO.[/yellow]"
            )
            raise SystemExit(1)
        
        if not self.state:
            self.console.print("[yellow]Iniciando con datos DEMO...[/yellow]")
            self.state = self._generate_seed_data()
            self.repo.save(self.state)

        self.workflow = TimetablingWorkflow(self.state)
        self.conversation_state: ConversationState = None
        self.debug_mode = False
        # True tras un primer Ctrl+C en el prompt vacío: un segundo Ctrl+C sale del programa
        self.exit_armed = False
        # Copia de las restricciones con las que se calculó last_schedule.
        # /schedule la compara con las actuales para avisar si el horario quedó desactualizado
        self.constraints_used_for_schedule = None
        # NUEVO: Memoria caché para almacenar el último horario generado por el solver
        self.last_schedule = None

    def _generate_seed_data(self) -> SystemState:
        """Genera un entorno escolar básico para pruebas inmediatas."""
        # Instanciamos un estado global vacío
        state = SystemState()
        # Configuramos una escuela de Lunes a Viernes con 6 bloques diarios
        state.school = School(
            id="S1", name="Escuela Técnica", 
            working_days=[DayOfWeek.MONDAY, DayOfWeek.TUESDAY, DayOfWeek.WEDNESDAY, DayOfWeek.THURSDAY, DayOfWeek.FRIDAY],
            blocks_per_day=6,
            # Mapeamos los turnos a índices de bloques reales
            period_mappings={TimePeriod.MORNING: [0, 1, 2], TimePeriod.AFTERNOON: [3, 4, 5]}
        )
        # Agregamos dos profesores de prueba
        state.knowledge_base.teachers.extend([
            Teacher(id="T1", name="Alan Turing"), Teacher(id="T2", name="Ada Lovelace")
        ])
        # Agregamos dos materias de prueba
        state.knowledge_base.subjects.extend([
            Subject(id="Sub1", name="Matemáticas"), Subject(id="Sub2", name="Programación")
        ])
        # Agregamos un grupo de estudiantes
        state.knowledge_base.groups.append(StudentGroup(id="G1", name="5to Año"))
        # Creamos los cursos vinculando Profesor, Materia y Grupo
        state.knowledge_base.courses.extend([
            Course(id="C1", subject_id="Sub1", teacher_id="T1", group_id="G1"),
            Course(id="C2", subject_id="Sub2", teacher_id="T2", group_id="G1")
        ])
        # Creamos las lecciones (eventos a programar) con duración de 2 bloques cada una
        state.knowledge_base.lessons.extend([
            Lesson(id="L1", course_id="C1", duration=2),
            Lesson(id="L2", course_id="C2", duration=2)
        ])
        # Retornamos el estado poblado
        return state

    # ==========================================
    # RENDERIZADO VISUAL (
    # ==========================================

    def show_entities(self) -> None:
        """Renderiza todas las entidades del sistema en tablas modernas y claras."""
        # Imprimimos un título de sección
        self.console.print("\n[bold cyan]=== ENTIDADES DEL SISTEMA ===[/bold cyan]\n")
        
        # 1. Tabla de Profesores
        # Creamos la tabla con bordes redondeados estilo moderno
        t_table = Table(title="Profesores", box=box.ROUNDED, header_style="bold magenta")
        t_table.add_column("ID", style="dim")
        t_table.add_column("Nombre", style="bold white")
        # Poblamos la tabla iterando sobre la base de conocimiento
        for t in self.state.knowledge_base.teachers:
            t_table.add_row(t.id, t.name)
        self.console.print(t_table)

        # 2. Tabla de Materias
        s_table = Table(title="Materias", box=box.ROUNDED, header_style="bold blue")
        s_table.add_column("ID", style="dim")
        s_table.add_column("Nombre", style="bold white")
        for s in self.state.knowledge_base.subjects:
            s_table.add_row(s.id, s.name)
        self.console.print(s_table)

        # 3. Tabla de Cursos (Relaciones)
        c_table = Table(title="Cursos (Relaciones)", box=box.ROUNDED, header_style="bold green")
        c_table.add_column("ID", style="dim")
        c_table.add_column("Materia")
        c_table.add_column("Profesor")
        c_table.add_column("Grupo")
        
        # Diccionarios auxiliares para resolver IDs a nombres rápidamente (O(1))
        subj_dict = {s.id: s.name for s in self.state.knowledge_base.subjects}
        teach_dict = {t.id: t.name for t in self.state.knowledge_base.teachers}
        group_dict = {g.id: g.name for g in self.state.knowledge_base.groups}
        
        for c in self.state.knowledge_base.courses:
            # Resolvemos los nombres para mostrarlos en la tabla
            c_table.add_row(c.id, subj_dict.get(c.subject_id, ""), teach_dict.get(c.teacher_id, ""), group_dict.get(c.group_id, ""))
        self.console.print(c_table)

    def render_schedule(self, assignments: list) -> None:
        """Transforma la lista plana de asignaciones en una grilla 2D visual."""
        if not assignments:
            self.console.print("[yellow]No hay horario generado. Ejecuta /solve primero.[/yellow]")
            return

        # Diccionarios auxiliares para resolver nombres
        lesson_to_course = {l.id: l.course_id for l in self.state.knowledge_base.lessons}
        course_dict = {c.id: c for c in self.state.knowledge_base.courses}
        subject_dict = {s.id: s.name for s in self.state.knowledge_base.subjects}
        teacher_dict = {t.id: t.name for t in self.state.knowledge_base.teachers}

        # Generamos una tabla por grupo: dos grupos pueden tener clase en el mismo
        # bloque, por lo que una única grilla ocultaría asignaciones válidas.
        for group in self.state.knowledge_base.groups:
            group_assignments = [
                asg for asg in assignments
                if course_dict[lesson_to_course[asg.lesson_id]].group_id == group.id
            ]
            if not group_assignments:
                continue

            table = Table(title=f"Horario de {group.name}", box=box.ROUNDED, show_header=True, header_style="bold cyan")
            table.add_column("Bloque", style="dim", width=10)

            # Añadimos una columna por cada día lectivo configurado en la escuela
            for day in self.state.school.working_days:
                table.add_column(day.value.capitalize(), justify="center")

            # Inicializamos una matriz 2D vacía (Bloques x Días) con guiones
            matrix = [["---" for _ in range(len(self.state.school.working_days))] for _ in range(self.state.school.blocks_per_day)]

            # Poblamos la matriz con las asignaciones del grupo
            for asg in group_assignments:
                course = course_dict[lesson_to_course[asg.lesson_id]]
                # Formateamos el texto de la celda: Materia en negrita, Profesor en dimensión menor
                cell_text = f"[bold]{subject_dict[course.subject_id]}[/bold]\n[dim]({teacher_dict[course.teacher_id]})[/dim]"

                # Llenamos las celdas hacia abajo dependiendo de la duración de la lección
                for offset in range(asg.duration):
                    matrix[asg.start_block + offset][asg.day_index] = cell_text

            # Insertamos las filas de la matriz en la tabla de rich
            for t in range(self.state.school.blocks_per_day):
                table.add_row(f"Bloque {t}", *matrix[t])

            # Imprimimos la tabla del grupo
            self.console.print(table)

    def _render_debug_panel(self, node_name: str, node_update: dict) -> None:
        """Renderiza un panel de depuración para un nodo específico."""
        node_styles = {
            "interpreter": ("Intérprete Semántico", "magenta"),
            "grounder": ("Entity Grounder", "blue"),
            "validator": ("Validador Semántico", "yellow"),
            "store": ("Repositorio", "green"),
            "responder": ("Generador de Respuesta", "cyan")
        }
        title, color = node_styles.get(node_name, (node_name, "white"))
        
        
        # Formateamos el diccionario asegurando que NO escape los caracteres Unicode (tildes, emojis)
        json_str = json.dumps(node_update, indent=2, default=str, ensure_ascii=False)
        # Usamos Syntax de rich para colorear el JSON
        syntax = Syntax(json_str, "json", theme="monokai", word_wrap=True)
        
        # Envolvemos la sintaxis en un Panel con el título del nodo
        panel = Panel(syntax, title=title, border_style=color, padding=(1, 2))
        self.console.print(panel)

    # ==========================================
    # LÓGICA DE NEGOCIO Y ORQUESTACIÓN
    # ==========================================

    def handle_solve(self):
        """Ejecuta el pipeline matemático y guarda el resultado."""
        self.console.print("[cyan]Compilando restricciones ...[/cyan]")
        # Instanciamos el constructor de dominio
        builder = DomainConstraintBuilder(self.state.school)
        # Traducimos la IR a restricciones matemáticas
        # (junto con la posición de origen de cada una, para numerar el núcleo de conflicto como /state)
        math_constraints, sources = builder.build_with_sources(self.state.repository.constraints)
        
        self.console.print("[cyan]Iniciando motor CP-SAT...[/cyan]")
        # Instanciamos el solver
        solver = TimetablingSolver(self.state, math_constraints, source_indices=sources)
        
        # Ejecutamos la búsqueda con un spinner visual
        with self.console.status("[bold green]Buscando solución óptima...[/bold green]", spinner="bouncingBar"):
            result = solver.solve(time_limit_seconds=10.0)
        
        # Evaluamos el resultado
        if result.status in ["OPTIMAL", "FEASIBLE"]:
            self.console.print(f"[bold green]¡Solución encontrada! (Status: {result.status})[/bold green]")
            # Guardamos el resultado en caché para el comando /schedule
            self.last_schedule = result.assignments
            # Guardamos con qué restricciones se calculó, para detectar si queda desactualizado
            self.constraints_used_for_schedule = self._current_constraints()
            # Renderizamos inmediatamente
            self.render_schedule(self.last_schedule)
        elif result.status == "INFEASIBLE":
            self.console.print("[bold red]El problema es matemáticamente imposible (INFEASIBLE).[/bold red]")
            if result.conflicting_indices:
                self.console.print("Las siguientes restricciones entran en conflicto directo:")
                # Mostramos el Unsat Core con la misma numeración y descripción que /state
                for position in result.conflicting_indices:
                    self.console.print(f" [red]{self._describe_stored(position)}[/red]")
                self.console.print("[dim]Modifica o elimina al menos una de ellas para obtener un horario.[/dim]")
            else:
                # Sin núcleo de conflicto: el problema está en los datos base, no en las restricciones del usuario
                self.console.print(
                    "[yellow]Ninguna restricción del usuario explica el conflicto. Revisa los datos base "
                    "(por ejemplo, más bloques de clase por grupo o docente que bloques disponibles en la semana).[/yellow]"
                )
        elif result.status == "INVALID_DATA":
            # Datos base inconsistentes: mostramos el motivo concreto
            self.console.print("[bold red]No se puede calcular el horario porque los datos base son inválidos:[/bold red]")
            for problem in result.data_problems:
                self.console.print(f" - [red]{problem}[/red]")
        else:
            self.console.print(f"[yellow]El solver terminó con estado: {result.status}[/yellow]")

    def _describe_stored(self, position: int) -> str:
        """Número (desde 1) y descripción de la restricción guardada en esa posición del repositorio."""
        constraint = self.state.repository.constraints[position]
        return f"{position + 1}. {escape(describe_constraint(constraint, self.state.knowledge_base))}"

    def _current_constraints(self) -> tuple:
        """Copia de las restricciones actuales, para compararla con la usada en el último /solve."""
        return tuple(c.model_dump_json() for c in self.state.repository.constraints)

    def _show_schedule(self) -> None:
        """Muestra el último horario y avisa si las restricciones cambiaron desde que se calculó."""
        if self.last_schedule and self.constraints_used_for_schedule != self._current_constraints():
            self.console.print(
                "[yellow]⚠ Las restricciones cambiaron desde que se calculó este horario. "
                "Ejecuta /solve para actualizarlo.[/yellow]"
            )
        self.render_schedule(self.last_schedule)

    def process_with_stream(self, user_input: str):
        """
        Ejecuta el grafo de LangGraph interceptando el flujo nodo por nodo.
        Esto permite mostrar el modo debug en tiempo real y actualizar el estado manualmente.
        """
        # 1. Inicializamos o preparamos el estado para el nuevo turno
        if self.conversation_state is None:
            self.conversation_state = {
                "user_input": user_input,
                "pending_clarification": None,
                "pending_missing_slots": None,
                "clarification_request": None,
                "extracted_constraints": [],
                "system_response": None,
                "errors": []
            }
        else:
            self.conversation_state["user_input"] = user_input
            self.conversation_state["system_response"] = None
            self.conversation_state["errors"] = []
            self.conversation_state["extracted_constraints"] = []
        # La marca de slot-filling solo vale para el turno en que se completó el dato
        self.conversation_state["slot_filled"] = False

        # Se marca cuando el nodo Store ya guardó la restricción en este turno
        stored_flag = {"stored": False}

        # 2. Ejecutamos el grafo en modo 'updates' para recibir la salida de cada nodo
        try:
            self._run_graph_stream(stored_flag)
        except KeyboardInterrupt:
            # Si la restricción ya se guardó, Ctrl+C solo interrumpe la redacción de la
            # respuesta: lo informamos y guardamos en disco, en lugar de decir "cancelada".
            if not stored_flag["stored"]:
                raise
            self.repo.save(self.state)
            self.conversation_state = None
            self.console.print(
                "\n[yellow]La restricción ya estaba guardada; solo se canceló la redacción de la respuesta.[/yellow]"
            )
            return

        # 4. Guardamos el estado global en disco tras finalizar el turno
        self.repo.save(self.state)

    def _run_graph_stream(self, stored_flag: dict) -> None:
        """Ejecuta el grafo nodo por nodo y aplica cada actualización al estado de la conversación."""
        with self.console.status("[dim]Procesando...[/dim]", spinner="dots"):
            for event in self.workflow.graph.stream(self.conversation_state, stream_mode="updates"):
                # event es un diccionario {nombre_del_nodo: actualizacion_de_estado}
                for node_name, node_update in event.items():
                    
                    # Si el modo debug está activo, renderizamos el panel del nodo
                    if self.debug_mode:
                        self._render_debug_panel(node_name, node_update)
                    
                    for key, value in (node_update or {}).items():
                        if key in ("extracted_constraints", "errors"):
                            self.conversation_state[key].extend(value)
                        else:
                            self.conversation_state[key] = value

                    # Registramos que la restricción ya quedó guardada en este turno
                    if node_name == "store":
                        stored_flag["stored"] = True

    # ==========================================
    # AYUDA DE COMANDOS Y SALIDA
    # ==========================================

    def _print_commands(self) -> None:
        """Muestra un recordatorio compacto de los comandos disponibles y de los atajos."""
        commands = "  ".join(f"[cyan]{cmd}[/cyan] [dim]{desc}[/dim]" for cmd, desc in COMMANDS)
        self.console.print(f"\n[dim]Comandos:[/dim] {commands}")
        self.console.print("[dim]Ctrl+C: cancelar la operación en curso · Ctrl+C dos veces seguidas: salir[/dim]")

    def _has_pending_dialog(self) -> bool:
        """Indica si hay un sub-diálogo (aclaración o datos faltantes) esperando respuesta."""
        return bool(self.conversation_state) and bool(
            self.conversation_state.get("pending_clarification")
            or self.conversation_state.get("pending_missing_slots")
        )

    def _exit(self) -> None:
        """Guarda el estado y termina el programa de forma ordenada."""
        self.console.print("[dim]Guardando estado y saliendo...[/dim]")
        self.repo.save(self.state)
        sys.exit(0)

    def _handle_interrupt(self, busy: bool) -> None:
        """
        Gestiona Ctrl+C como en la mayoría de los programas de terminal:
          - Durante una operación o un sub-diálogo: cancela y vuelve al prompt.
          - En el prompt vacío: el primer Ctrl+C avisa, el segundo seguido sale.
        """
        if busy or self._has_pending_dialog():
            self.conversation_state = None
            self.exit_armed = False
            self.console.print("\n[yellow]Operación cancelada.[/yellow]")
            self._print_commands()
            return

        if self.exit_armed:
            self.console.print()
            self._exit()

        self.exit_armed = True
        self.console.print("\n[dim]Presiona Ctrl+C otra vez para salir (o escribe /exit).[/dim]")

    # ==========================================
    # LECTURA DE ENTRADA
    # ==========================================

    def _read_input(self) -> str:
        """Lee la siguiente entrada según el estado de la conversación."""
        # 1. Ambigüedad de Entidades (Menú interactivo con flechas)
        if self.conversation_state and self.conversation_state.get("pending_clarification"):
            ctx = self.conversation_state["pending_clarification"]
            # unsafe_ask() propaga Ctrl+C como KeyboardInterrupt (ask() lo silencia y
            # devuelve None, lo que volvía a mostrar el menú indefinidamente)
            user_input = questionary.select(
                self.conversation_state["clarification_request"],
                choices=ctx.candidates + [CANCEL_OPTION]
            ).unsafe_ask()
            # Traducimos la opción del menú al comando de cancelación del workflow
            return "cancelar" if user_input == CANCEL_OPTION else user_input

        # 2. Slot-Filling Incompleto (Inline Prompting)
        if self.conversation_state and self.conversation_state.get("pending_missing_slots"):
            self.console.print(f"[bold cyan]🤖 {self.conversation_state['clarification_request']}[/bold cyan]")
            return self.console.input("[bold cyan]╰─>[/bold cyan] ")

        # 3. Flujo Normal
        return self.console.input("\n[bold green]╭─ Tú[/bold green]\n[bold green]╰─>[/bold green] ")

    # ==========================================
    # COMANDOS ESPECIALES
    # ==========================================

    def _handle_command(self, cmd: str) -> bool:
        """Ejecuta un comando especial. Devuelve False si el texto no es un comando."""
        if cmd == "/exit":
            self._exit()

        elif cmd == "/solve":
            self.handle_solve()

        elif cmd == "/schedule":
            # Antes se mostraba el horario aunque estuviera desactualizado
            self._show_schedule()

        elif cmd == "/entities":
            self.show_entities()

        elif cmd == "/debug":
            # Alternamos el valor booleano del modo debug
            self.debug_mode = not self.debug_mode
            # En modo debug también se muestran en pantalla los logs detallados;
            # fuera de él solo los avisos y errores (el detalle siempre queda en el archivo).
            set_console_level(logging.DEBUG if self.debug_mode else logging.WARNING)
            estado_str = "ACTIVADO" if self.debug_mode else "DESACTIVADO"
            color = "green" if self.debug_mode else "red"
            self.console.print(f"[bold {color}]Modo Debug {estado_str}[/bold {color}] [dim](log completo en {LOG_FILE})[/dim]")

        elif cmd == "/state":
            count = len(self.state.repository.constraints)
            self.console.print(f"[blue]Restricciones activas en memoria: {count}[/blue]")
            for i, c in enumerate(self.state.repository.constraints):
                # Descripción legible, con la misma numeración que el núcleo de conflicto de /solve
                line = f" {self._describe_stored(i)}"
                # En modo debug agregamos el JSON completo de la restricción
                if self.debug_mode:
                    line += f" [dim]{escape(c.model_dump_json(exclude_none=True))}[/dim]"
                
                # Mientras los pesos no se usen (USE_CUSTOM_WEIGHTS = False), aclaramos que la
                # prioridad guardada no influye en el horario, para no confundir al usuario.
                if hasattr(c, "weight") and not USE_CUSTOM_WEIGHTS:
                    line += " [dim](la prioridad no tiene efecto en esta versión)[/dim]"
                self.console.print(line)

        elif cmd == "/delete" or cmd.startswith("/delete "):
            self._delete_constraint(cmd[len("/delete"):].strip())

        elif cmd == "/clear":
            self.state.repository.clear()
            self.repo.save(self.state)
            self.console.print("[green]Memoria de restricciones borrada.[/green]")

        elif cmd == "/help":
            self._print_commands()
            return True

        elif cmd.startswith("/"):
            self.console.print(f"[yellow]Comando desconocido: {cmd}[/yellow]")

        else:
            return False

        # Al terminar un comando recordamos los comandos disponibles
        self._print_commands()
        return True

    def _delete_constraint(self, argument: str = "") -> None:
        """
        Elimina una restricción guardada. Sin argumento muestra un menú navegable con las
        flechas, como el de aclaración de ambigüedades; con un número (ej. '/delete 2')
        elimina directamente la restricción con ese número de /state.
        """
        constraints = self.state.repository.constraints
        if not constraints:
            self.console.print("[yellow]No hay restricciones guardadas para eliminar.[/yellow]")
            return

        if argument:
            # Número tal como lo muestra /state (desde 1)
            if not argument.isdigit() or not 1 <= int(argument) <= len(constraints):
                self.console.print(f"[yellow]Indica un número entre 1 y {len(constraints)} (ver /state).[/yellow]")
                return
            position = int(argument) - 1
        else:
            # Opciones con la misma numeración y descripción que /state
            options = {
                f"{i + 1}. {describe_constraint(c, self.state.knowledge_base)}": i
                for i, c in enumerate(constraints)
            }
            # unsafe_ask() propaga Ctrl+C como KeyboardInterrupt (cancela la operación)
            choice = questionary.select(
                "¿Qué restricción quieres eliminar?",
                choices=list(options) + [CANCEL_OPTION],
            ).unsafe_ask()
            if choice == CANCEL_OPTION:
                self.console.print("[yellow]Operación cancelada.[/yellow]")
                return
            position = options[choice]

        # Describimos antes de eliminar, para informar qué se borró
        description = self._describe_stored(position)
        self.state.repository.remove(position)
        self.repo.save(self.state)
        self.console.print(f"[green]Restricción eliminada:[/green] {description}")
        # Si quedaron restricciones después de la eliminada, su número bajó en uno
        if position < len(self.state.repository.constraints):
            self.console.print("[dim]Las restricciones siguientes cambian de número; usa /state para verlas.[/dim]")

    # BUCLE PRINCIPAL
    def run(self):
        """Bucle principal de la aplicación."""
        # Limpiamos la pantalla
        self.console.clear()
        # Imprimimos el banner de bienvenida
        self.console.print(Panel.fit(
            "[bold blue]School Timetabling Assistant [/bold blue]\n"
            "Escribe una restricción en lenguaje natural o usa un comando."
        ))
        self._print_commands()

        # Bucle infinito
        while True:
            # Indica si hay una operación en curso (para decidir qué hace Ctrl+C)
            busy = False
            try:
                user_input = self._read_input()
                # Cualquier entrada válida desarma la salida por doble Ctrl+C
                self.exit_armed = False

                # Ignoramos entradas vacías
                if not user_input.strip():
                    continue

                # manejo de comandos
                busy = True
                if self._handle_command(user_input.lower().strip()):
                    continue

                # PROCESAMIENTO
                # Si no es un comando, enviamos el texto al 
                self.process_with_stream(user_input)

                # Renderizado respuesta final
                # Mostramos errores en rojo
                if self.conversation_state.get("errors"):
                    for error in self.conversation_state["errors"]:
                        self.console.print(f"[bold red]❌ {error}[/bold red]")

                # Mostramos la respuesta natural del LLM en un panel
                if self.conversation_state.get("system_response"):
                    self.console.print(Panel(self.conversation_state["system_response"], title="Asistente", border_style="blue"))

                # Si la operación terminó (no quedó una pregunta pendiente), recordamos los comandos
                if not self._has_pending_dialog():
                    self._print_commands()

            except KeyboardInterrupt:
                self._handle_interrupt(busy)
            except EOFError:
                # (Ctrl+Z + Enter en Windows): fin de la entrada, salimos guardando
                self.console.print()
                self._exit()
            except Exception as e:
                self.console.print(f"\n[bold red]Error crítico del sistema: {e}[/bold red]")
                self._print_commands()
