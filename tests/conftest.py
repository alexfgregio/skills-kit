import importlib.util
import sys
from pathlib import Path
from types import ModuleType

RAIZ = Path(__file__).resolve().parents[1]
AVALIAR = RAIZ / "templates/skills/avaliar-skills/scripts"
VARRER = RAIZ / "templates/skills/auditoria-seguranca/scripts/varrer.py"

sys.path.insert(0, str(AVALIAR))


def carregar_varrer() -> ModuleType:
    spec = importlib.util.spec_from_file_location("varrer", VARRER)
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["varrer"] = modulo
    spec.loader.exec_module(modulo)
    return modulo
