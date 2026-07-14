import importlib.util
import sys
import types
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "services/operational_core/lambda_handler.py"
sys.path.insert(0, str(MODULE_PATH.parent))
sys.modules.setdefault("boto3", types.SimpleNamespace())
SPEC = importlib.util.spec_from_file_location("operational_lambda_handler", MODULE_PATH)
assert SPEC and SPEC.loader
lambda_handler = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lambda_handler)


def test_capability_document_is_a_no_write_proof_profile(monkeypatch) -> None:
    monkeypatch.setenv("OWNER_ID", "owner_example")
    monkeypatch.setenv("CORE_VERSION", "0.1.0")

    response = lambda_handler.handler({"path": "/.well-known/core"}, object())

    assert response["statusCode"] == 200
    assert '"status":"proof_only"' in response["body"]
    assert '"capture":false' in response["body"]
    assert '"work_completed":"/v1/updates/work-completed"' in response["body"]
