from dataclasses import dataclass, field
from typing import List

@dataclass
class SessionConfig:
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    allowed_namespaces: List[str] = field(default_factory=list)
