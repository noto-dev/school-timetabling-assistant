"""Batería de evaluación de la interpretación de frases.

ESTE ES EL SCRIPT QUE EVALÚA LAS FRASES. Las 110 frases están en un único
archivo, bateria_110.py, con lo esperado de cada una:

  * 100 frases que SÍ son restricciones, 10 por cada uno de los 10 tipos,
    desde formulaciones simples hasta variantes difíciles (nombres abreviados,
    referencias indirectas, pedidos que deben rechazarse).
  * 10 frases que NO son restricciones: saludos, preguntas, temas ajenos,
    comentarios sobre la escuela y pedidos de comandos.

Antes de usar el modelo se comprueba que lo esperado de cada frase ("aceptada"
o "rechazada") coincida con lo que hoy decide el validador del sistema.

Cada frase se procesa con la misma cadena que usa el sistema: clasificación y
extracción (modelo de lenguaje), vinculación de entidades y validación.

  * Frase de restricción: es correcta si produce exactamente la restricción
    esperada (o si el validador la rechaza, cuando lo esperado es el rechazo).
  * Frase que no es restricción: es correcta si el clasificador responde
    'unknown', es decir, si no se produce ninguna restricción. Si se produce
    alguna, se registra además si se habría guardado (pasando vinculación y
    validación) o si el sistema la habría frenado antes.

Ningún archivo del sistema se modifica.

Uso, desde la carpeta del proyecto (con Ollama en marcha):
    .venv\Scripts\python.exe tests\eval_bateria.py              # ejecuta la batería
    .venv\Scripts\python.exe tests\eval_bateria.py --verificar  # solo lista la batería, sin usar el modelo

Resultados en tests/resultados/ (cada ejecución los sobrescribe):
    bateria.json   las 110 frases y lo esperado de cada una
    casos.jsonl    el resultado de cada frase
    resumen.json   totales por tipo
    tabla.tex      filas de la tabla del capítulo
    frases_evaluadas.md  la lista legible de todas las frases y su resultado
"""
import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from pydantic import TypeAdapter

# Salida en UTF-8 también en la consola de Windows
sys.stdout.reconfigure(encoding="utf-8")

AQUI = Path(__file__).resolve().parent
# La carpeta del proyecto debe estar en sys.path para poder importar src
if str(AQUI.parent) not in sys.path:
    sys.path.insert(0, str(AQUI.parent))

from bateria_110 import BATERIA  

from src.application.exceptions import (  
    GroundingError, AmbiguousEntityError, EntityNotFoundError,
    IncompleteSlotError, ClassificationError, ExtractionError,
)
from src.application.grounder import EntityGrounder  
from src.application.state import SystemState, KnowledgeBase  
from src.application.validator import SemanticValidator, SemanticValidationError  
from src.domain.constraints import ConstraintIR  
from src.domain.entities import (  
    School, DayOfWeek, TimePeriod, Teacher, Subject, StudentGroup, Course, Lesson,
)

RESULTADOS = AQUI / "resultados"
LISTADO = RESULTADOS / "frases_evaluadas.md"

# Nombre en español de cada tipo.
NOMBRES = {
    "unavailability": "Indisponibilidad",
    "preassigned_timeslot": "Preasignación",
    "synchronized_lessons": "Sincronización",
    "min_days_between_lessons": "Separación mínima",
    "max_blocks_per_day": "Máximo de bloques diarios",
    "teacher_time_preference": "Preferencia de docente",
    "subject_time_preference": "Preferencia de materia",
    "max_consecutive_work": "Máximo de bloques consecutivos",
    "avoid_gaps": "Eliminación de huecos",
    "compact_days": "Compactación de días",
}
DESCONOCIDA = "unknown"
NOMBRES_TODOS = {**NOMBRES, DESCONOCIDA: "No es una restricción"}


DIAS_5 = [DayOfWeek.MONDAY, DayOfWeek.TUESDAY, DayOfWeek.WEDNESDAY,
          DayOfWeek.THURSDAY, DayOfWeek.FRIDAY]


def escuela_evaluacion() -> SystemState:
    """Escuela de referencia de la batería (capítulo 9): sus identificadores son los de bateria_110.py."""
    school = School(
        id="S1", name="Escuela Evaluación", working_days=DIAS_5, blocks_per_day=6,
        period_mappings={TimePeriod.MORNING: [0, 1, 2], TimePeriod.AFTERNOON: [3, 4, 5]},
    )
    kb = KnowledgeBase(
        teachers=[Teacher(id="T1", name="Alan Turing"), Teacher(id="T2", name="Ada Lovelace"),
                  Teacher(id="T3", name="Grace Hopper"), Teacher(id="T4", name="John von Neumann")],
        subjects=[Subject(id="Sub1", name="Matemática"), Subject(id="Sub2", name="Física"),
                  Subject(id="Sub3", name="Historia"), Subject(id="Sub4", name="Programación")],
        groups=[StudentGroup(id="G1", name="5to A"), StudentGroup(id="G2", name="5to B")],
        courses=[Course(id="C1", subject_id="Sub1", teacher_id="T1", group_id="G1"),
                 Course(id="C2", subject_id="Sub2", teacher_id="T2", group_id="G1"),
                 Course(id="C3", subject_id="Sub3", teacher_id="T3", group_id="G2"),
                 Course(id="C4", subject_id="Sub4", teacher_id="T4", group_id="G2")],
        lessons=[Lesson(id="L1", course_id="C1", duration=2), Lesson(id="L2", course_id="C2", duration=2),
                 Lesson(id="L3", course_id="C3", duration=1), Lesson(id="L4", course_id="C4", duration=2)],
    )
    return SystemState(school=school, knowledge_base=kb)


def armar_bateria() -> list:
    """Devuelve [(id, tipo, frase, esperada)] a partir de bateria_110.py;
    esperada es None en las frases 'unknown'."""
    adaptador = TypeAdapter(ConstraintIR)
    return [(c["id"], c["tipo"], c["frase"],
             adaptador.validate_python(c["restriccion"]) if c["restriccion"] is not None else None)
            for c in BATERIA]


def resultado_esperado(esperada, validador) -> str:
    """'aceptada', 'rechazada' o 'incompleta', según el validador actual.

    Algunas frases del conjunto piden algo que la escuela no admite (p. ej. el
    turno noche o un bloque inexistente): lo correcto es que el sistema las rechace.
    """
    try:
        validador.validate_constraint(esperada)
        return "aceptada"
    except SemanticValidationError:
        return "rechazada"
    except IncompleteSlotError:
        return "incompleta"


def resultados_esperados(casos: list, validador) -> dict:
    """Lo esperado de cada frase según bateria_110.py, comprobado contra el validador actual."""
    declarados = {c["id"]: c["esperado"] for c in BATERIA}
    for i, _, frase, esperada in casos:
        actual = resultado_esperado(esperada, validador) if esperada is not None else "ninguna"
        if actual != declarados[i]:
            raise ValueError(f"Frase {i} ({frase!r}): bateria_110.py dice '{declarados[i]}', "
                             f"pero el validador actual da '{actual}'")
    return declarados


def procesar(frase, esperada, esperado, interprete, vinculador, validador) -> dict:
    r = {"tipo_esperado": esperada.type, "resultado_esperado": esperado,
         "clasificacion_correcta": False, "correcta": False, "etapa_error": None, "detalle": ""}
    t0 = time.perf_counter()
    try:
        # 1-2. Clasificación y extracción
        try:
            cruda = interprete.extract_constraint(frase)
        except ClassificationError as e:
            r.update(etapa_error="clasificacion", detalle=f"Falla del modelo: {e}")
            return r
        except ExtractionError as e:
            r.update(clasificacion_correcta=True, etapa_error="extraccion", detalle=f"Falla del modelo: {e}")
            return r
        if cruda is None:
            r.update(etapa_error="clasificacion", detalle="Clasificada como desconocida")
            return r
        r["tipo_obtenido"] = cruda.type
        r["extraida"] = cruda.model_dump(mode="json", exclude_none=True)
        if cruda.type != esperada.type:
            r.update(etapa_error="clasificacion", detalle=f"Esperado {esperada.type}, obtenido {cruda.type}")
            return r
        r["clasificacion_correcta"] = True

        # 3. Vinculación
        try:
            vinculada = vinculador.ground_constraint(cruda)
        except AmbiguousEntityError as e:
            r.update(etapa_error="vinculacion", detalle=f"Ambigua: {e}")
            return r
        except EntityNotFoundError as e:
            r.update(etapa_error="vinculacion", detalle=f"No encontrada: {e}")
            return r
        except GroundingError as e:
            r.update(etapa_error="vinculacion", detalle=str(e))
            return r

        # 4. Validación
        try:
            final = validador.validate_constraint(vinculada)
        except SemanticValidationError as e:
            if esperado == "rechazada":
                r.update(correcta=True, detalle=f"Rechazada correctamente: {e}")
            else:
                r.update(etapa_error="validacion", detalle=f"Rechazada: {e}")
            return r
        except IncompleteSlotError as e:
            if esperado == "incompleta":
                r.update(correcta=True, detalle=f"Pidió los datos faltantes: {e.missing_fields}")
            else:
                r.update(etapa_error="extraccion" if esperado == "aceptada" else "validacion",
                         detalle=f"Faltan datos: {e.missing_fields}")
            return r

        r["final"] = final.model_dump(mode="json", exclude_none=True)
        if esperado != "aceptada":
            r.update(etapa_error="extraccion", detalle=f"Se aceptó, pero lo esperado era: {esperado}")
        elif final == esperada:
            r["correcta"] = True
        else:
            # El tipo y las entidades se resolvieron, pero algún dato no coincide
            r.update(etapa_error="extraccion",
                     detalle=f"Esperada {esperada.model_dump_json(exclude_none=True)}")
        return r
    except Exception as e:  # cualquier otra falla queda registrada, no corta la evaluación
        r.update(etapa_error="excepcion", detalle=f"{type(e).__name__}: {e}")
        return r
    finally:
        r["segundos"] = round(time.perf_counter() - t0, 3)


def procesar_desconocida(frase, interprete, vinculador, validador) -> dict:
    """Una frase que no es restricción: lo correcto es que no se produzca ninguna."""
    r = {"tipo_esperado": DESCONOCIDA, "resultado_esperado": "ninguna",
         "clasificacion_correcta": False, "correcta": False, "etapa_error": None, "detalle": ""}
    t0 = time.perf_counter()
    try:
        cruda = interprete.extract_constraint(frase)
        if cruda is None:
            r.update(clasificacion_correcta=True, correcta=True, detalle="Clasificada como desconocida")
            return r
        r["tipo_obtenido"] = cruda.type
        r["extraida"] = cruda.model_dump(mode="json", exclude_none=True)
        r["etapa_error"] = "clasificacion"
        try:
            validador.validate_constraint(vinculador.ground_constraint(cruda))
            r["detalle"] = f"Se interpretó como {cruda.type} y se habría guardado"
            r["se_habria_guardado"] = True
        except Exception as e:  # el sistema la frena (pregunta o rechaza) antes de guardarla
            r["detalle"] = f"Se interpretó como {cruda.type}, pero el sistema la frena: {type(e).__name__}"
            r["se_habria_guardado"] = False
        return r
    except Exception as e:  # una falla del modelo tampoco guarda nada, pero no es la respuesta esperada
        r.update(etapa_error="excepcion", detalle=f"{type(e).__name__}: {e}")
        return r
    finally:
        r["segundos"] = round(time.perf_counter() - t0, 3)


def resumir(filas: list) -> dict:
    por_tipo = defaultdict(list)
    for f in filas:
        por_tipo[f["tipo_esperado"]].append(f)
    resumen = {"total": len(filas), "tipos": {}}
    for tipo, fs in por_tipo.items():
        errores = Counter(f["etapa_error"] for f in fs if f["etapa_error"])
        resumen["tipos"][tipo] = {
            "frases": len(fs),
            "clasificacion_correcta": sum(f["clasificacion_correcta"] for f in fs),
            "correctas": sum(f["correcta"] for f in fs),
            "errores_por_etapa": dict(errores),
            "segundos_promedio": round(sum(f["segundos"] for f in fs) / len(fs), 2),
        }
    resumen["clasificacion_correcta"] = sum(f["clasificacion_correcta"] for f in filas)
    resumen["correctas"] = sum(f["correcta"] for f in filas)
    resumen["errores_por_etapa"] = dict(Counter(f["etapa_error"] for f in filas if f["etapa_error"]))
    if filas:
        resumen["segundos_promedio"] = round(sum(f["segundos"] for f in filas) / len(filas), 2)
    return resumen


def pct(a, b):
    return f"{100 * a / b:.0f}\\%" if b else "--"


def tabla_latex(resumen: dict) -> str:
    """Filas: tipo & frases & tipo correcto & bien interpretadas & porcentaje."""
    lineas = []
    for tipo, nombre in NOMBRES_TODOS.items():
        if tipo == DESCONOCIDA:
            lineas.append("        \\midrule")
        t = resumen["tipos"][tipo]
        lineas.append(f"        {nombre} & {t['frases']} & {t['clasificacion_correcta']} & "
                      f"{t['correctas']} & {pct(t['correctas'], t['frases'])} \\\\")
    n = resumen["total"]
    lineas.append("        \\midrule")
    lineas.append(f"        \\textbf{{Total}} & {n} & {resumen['clasificacion_correcta']} & "
                  f"{resumen['correctas']} & {pct(resumen['correctas'], n)} \\\\")
    return "\n".join(lineas) + "\n"


ETAPAS = {"clasificacion": "Error de clasificación", "extraccion": "Error de extracción",
          "vinculacion": "Error de vinculación", "validacion": "Error de validación",
          "excepcion": "Falla del modelo"}


def motivo(c: dict) -> str:
    if c["correcta"]:
        if c["resultado_esperado"] == "rechazada":
            return "Correcta (rechazada, como se esperaba)"
        if c["resultado_esperado"] == "ninguna":
            return "Correcta (no se produjo ninguna restricción)"
        return "Correcta"
    etapa = ETAPAS.get(c["etapa_error"], c["etapa_error"])
    obtenido = NOMBRES_TODOS.get(c.get("tipo_obtenido"), c.get("tipo_obtenido"))
    if c["resultado_esperado"] == "ninguna" and c.get("tipo_obtenido"):
        guardada = "se habría guardado" if c.get("se_habria_guardado") else "el sistema la frena antes de guardarla"
        return f"{etapa}: se interpretó como {obtenido}; {guardada}"
    if c["etapa_error"] == "clasificacion" and c.get("tipo_obtenido"):
        return f"{etapa}: se interpretó como {obtenido}"
    if "Faltan datos" in c["detalle"]:
        return f"{etapa}: no se extrajo a quién se aplica"
    return f"{etapa}: {c['detalle']}"


def listado_markdown(casos: list, filas: dict, modelo: str) -> str:
    L = ["# Batería de evaluación: frases testeadas", "",
         f"{len(casos)} frases procesadas con el sistema completo (clasificación, extracción, "
         f"vinculación y validación) usando el modelo `{modelo}` en Ollama, sobre la escuela de "
         "evaluación del capítulo 9. Generado por `eval_bateria.py`.", "",
         "- **Esperado**: *aceptada* (debe producir la restricción esperada), *rechazada* (pide algo "
         "que la escuela no admite) o *ninguna* (no es una restricción: no debe producir nada).",
         "- **Resultado**: si el sistema hizo lo esperado y, si no, en qué etapa falló.", ""]
    for tipo, nombre in NOMBRES_TODOS.items():
        delgrupo = [(i, f) for i, t, f, _ in casos if t == tipo]
        bien = sum(filas[i]["correcta"] for i, _ in delgrupo)
        L += [f"## {nombre} ({bien}/{len(delgrupo)})", "",
              "| # | Frase | Esperado | Resultado |", "|---|---|---|---|"]
        for i, f in delgrupo:
            c = filas[i]
            L.append(f"| {i} | {f} | {c['resultado_esperado'].capitalize()} | "
                     f"{'✅' if c['correcta'] else '❌'} {motivo(c)} |")
        L.append("")
    total = sum(c["correcta"] for c in filas.values())
    L += [f"**Total: {total}/{len(casos)} frases con el resultado esperado.**", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verificar", action="store_true", help="solo listar la batería, sin usar el modelo")
    args = ap.parse_args()

    estado = escuela_evaluacion()
    validador = SemanticValidator(estado)
    casos = armar_bateria()
    esperados = resultados_esperados(casos, validador)

    RESULTADOS.mkdir(exist_ok=True)
    (RESULTADOS / "bateria.json").write_text(json.dumps(
        [{"id": i, "tipo": t, "frase": f, "resultado_esperado": esperados[i],
          "esperada": e.model_dump(mode="json", exclude_none=True) if e is not None else None}
         for i, t, f, e in casos], ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Batería: {len(casos)} frases", dict(Counter(t for _, t, _, _ in casos)))
    print("Resultado esperado:", dict(Counter(esperados.values())))
    if args.verificar:
        for i, t, f, _ in casos:
            print(f"[{i:3d}] {NOMBRES_TODOS[t]:32s} {esperados[i]:9s} {f}")
        return

    from src.infrastructure.llm_interpreter import SemanticInterpreter
    interprete = SemanticInterpreter(last_block=estado.school.blocks_per_day - 1)
    vinculador = EntityGrounder(estado.knowledge_base)

    filas = {}
    inicio = time.perf_counter()
    with (RESULTADOS / "casos.jsonl").open("w", encoding="utf-8") as salida:
        for i, tipo, frase, esperada in casos:
            if esperada is None:
                r = procesar_desconocida(frase, interprete, vinculador, validador)
            else:
                r = procesar(frase, esperada, esperados[i], interprete, vinculador, validador)
            r = {"id": i, "frase": frase, **r}
            filas[i] = r
            salida.write(json.dumps(r, ensure_ascii=False) + "\n")
            salida.flush()
            marca = "OK " if r["correcta"] else f"ERR {r['etapa_error']}"
            print(f"[{i:3d}/{len(casos)}] {marca:16s} {r['segundos']:5.1f}s  {frase}")

    resumen = resumir(list(filas.values()))
    resumen["modelo"] = getattr(interprete.llm, "model", "desconocido")
    resumen["minutos_totales"] = round((time.perf_counter() - inicio) / 60, 1)
    (RESULTADOS / "resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    (RESULTADOS / "tabla.tex").write_text(tabla_latex(resumen), encoding="utf-8")
    LISTADO.write_text(listado_markdown(casos, filas, resumen["modelo"]), encoding="utf-8")

    n = resumen["total"]
    print(f"\nCon el resultado esperado: {resumen['correctas']}/{n}")
    print(f"Clasificación correcta: {resumen['clasificacion_correcta']}/{n}")
    print(f"Errores por etapa: {resumen['errores_por_etapa']}")
    print(f"Tiempo medio por frase: {resumen.get('segundos_promedio')} s")
    print(f"Listado de frases en {LISTADO}")


if __name__ == "__main__":
    main()
