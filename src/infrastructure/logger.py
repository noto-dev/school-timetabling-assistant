#OK
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys

LOG_FILE = Path(__file__).resolve().parents[2] / "logs" / "app.log"

# Definimos un formato estricto: Fecha/Hora | Nivel | Módulo | Mensaje
_FORMATTER = logging.Formatter(
    fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

# Handlers compartidos por todos los loggers del sistema (se crean una sola vez).
# - Terminal: solo avisos y errores (WARNING o superior), para no ensuciar la CLI.
# - Archivo: todo el detalle (DEBUG), rotando a los 1 MB y conservando 3 copias.
_console_handler = logging.StreamHandler(sys.stdout)
_console_handler.setLevel(logging.WARNING)
_console_handler.setFormatter(_FORMATTER)

_file_handler = None


def _get_file_handler() -> logging.Handler:
    """Crea (una sola vez) el handler del archivo de log, creando la carpeta si hace falta."""
    global _file_handler
    if _file_handler is None:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        # delay=True: el archivo se abre recién al escribir el primer mensaje
        _file_handler = RotatingFileHandler(
            LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True
        )
        _file_handler.setLevel(logging.DEBUG)
        _file_handler.setFormatter(_FORMATTER)
    return _file_handler


def set_console_level(level: int) -> None:
    """
    Cambia qué se muestra en la terminal. La CLI lo usa en /debug para ver el detalle
    (DEBUG) mientras el modo está activo y volver a WARNING al desactivarlo.
    El archivo de log siempre registra todo.
    """
    _console_handler.setLevel(level)


# Definimos una función para configurar y obtener el logger principal
def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.propagate = False
    if logger.handlers:
        return logger
    logger.setLevel(logging.DEBUG)
    logger.addHandler(_console_handler)
    logger.addHandler(_get_file_handler())
    return logger
