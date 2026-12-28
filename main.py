from src.infrastructure.logger import get_logger
from src.infrastructure.cli import TimetablingCLI
logger = get_logger(__name__)

def main() -> None:
    """Punto de entrada principal de la aplicación."""
    # Registramos el inicio en los logs
    logger.info("Iniciando School Timetabling Assistant (CLI)...")
    
    try:
        # Instanciamos la interfaz de línea de comandos
        cli = TimetablingCLI()
        # Ejecutamos el bucle infinito 
        cli.run()
    except KeyboardInterrupt:
        logger.info("Ejecución interrumpida por el usuario.")
    except Exception as e:
        logger.critical(f"Fallo fatal en la aplicación: {e}")

if __name__ == "__main__":
    main()