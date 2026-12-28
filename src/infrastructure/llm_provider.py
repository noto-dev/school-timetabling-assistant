## OK
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_ollama import ChatOllama

def get_default_llm(temperature: float = 0.0) -> BaseChatModel:
    return ChatOllama(model="gemma4", temperature=temperature, reasoning=False)