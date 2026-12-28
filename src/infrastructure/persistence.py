# OK
import os
from pathlib import Path
import tempfile
from typing import Optional
from src.application.state import SystemState
from src.infrastructure.logger import get_logger
logger = get_logger(__name__)

class SystemStateRepository:
    """
    Repositorio para administrar el SystemState.
    """
    def __init__(self, file_path: str = "data/system_state.json"):
        self.file_path = Path(file_path)
        # Nos aseguramos de que el directorio padre exista (ej. crea la carpeta 'data/')
        self.file_path.parent.mkdir(parents=True, exist_ok=True)

    def save(self, state: SystemState) -> None:
        """
        Serializa el estado a JSON y lo guarda en disco.
        """
        logger.info(f"Guardando estado del sistema en {self.file_path}...")
        
        try:
            json_data = state.model_dump_json(indent=2)
            temp_file = tempfile.NamedTemporaryFile(
                mode='w', 
                dir=self.file_path.parent, 
                delete=False, 
                encoding='utf-8'
            )
            temp_path = temp_file.name
            temp_file.write(json_data)
            temp_file.flush()
            os.fsync(temp_file.fileno())
            temp_file.close()
            os.replace(temp_path, self.file_path)
            logger.info("Estado guardado exitosamente.")
            
        except Exception as e:
            logger.error(f"Error al guardar el estado: {e}")
            if 'temp_path' in locals() and os.path.exists(temp_path):
                os.remove(temp_path)
            raise e

    def load(self) -> Optional[SystemState]:
        """
        Carga el estado desde el archivo JSON.
        Retorna None si el archivo no existe.
        """
        if not self.file_path.exists():
            logger.info(f"No se encontró archivo en {self.file_path}. Se iniciará un estado vacío.")
            return None
            
        logger.info(f"Cargando estado del sistema desde {self.file_path}...")
        try:
            # Leemos el contenido crudo del archivo
            json_data = self.file_path.read_text(encoding='utf-8')
            state = SystemState.model_validate_json(json_data)
            logger.info("Estado cargado y validado exitosamente.")
            return state
            
        except Exception as e:
            logger.error(f"Error al cargar o validar el estado: {e}")
            raise e