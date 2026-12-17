"""Exercise the disturbance verification policy without ROS or DDS."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_disturbance.py"
spec = importlib.util.spec_from_file_location("recovery_check_disturbance", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def test_single_read_only_request(monkeypatch):
    requests = []
    destroyed = []
    bool_type = 1
    response = SimpleNamespace(values=[
        SimpleNamespace(type=bool_type, bool_value=True),
        SimpleNamespace(type=bool_type, bool_value=False),
    ])
    future = SimpleNamespace(done=lambda: True, result=lambda: response)
    client = SimpleNamespace(
        wait_for_service=lambda timeout_sec: timeout_sec == 60.0,
        call_async=lambda req: requests.append(req.names) or future,
    )
    node = SimpleNamespace(
        create_client=lambda service, name: client,
        destroy_client=lambda item: destroyed.append(item),
    )
    service = SimpleNamespace(Request=lambda names: SimpleNamespace(names=names))
    monkeypatch.setitem(sys.modules, "rclpy", SimpleNamespace(
        spin_until_future_complete=lambda *args, **kwargs: None))
    monkeypatch.setitem(sys.modules, "rcl_interfaces.msg", SimpleNamespace(
        ParameterType=SimpleNamespace(PARAMETER_BOOL=bool_type)))
    monkeypatch.setitem(sys.modules, "rcl_interfaces.srv", SimpleNamespace(GetParameters=service))
    assert check.read_parameters(node, check.CONTROLLER, 60.0) == (True, False)
    assert requests == [["disturbance.enabled", "disturbance.kinematic"]]
    assert destroyed == [client]


def test_retry_until_both_flags_are_correct(monkeypatch):
    responses = iter([TimeoutError("timeout"), (False, False), (True, True), (True, False)])
    calls = []
    pauses = []

    def read(node, controller, timeout):
        calls.append((controller, timeout))
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(check, "read_parameters", read)
    monkeypatch.setattr(check.time, "sleep", pauses.append)
    check.require_disturbance(object())
    assert calls == [(check.CONTROLLER, 60.0)] * 4
    assert pauses == [2.0] * 3


def test_old_bringup_fails_after_five_attempts(monkeypatch):
    calls = []
    pauses = []
    monkeypatch.setattr(check, "read_parameters", lambda *args: calls.append(args) or (False, False))
    monkeypatch.setattr(check.time, "sleep", pauses.append)
    with pytest.raises(RuntimeError, match="SURA_DISTURBANCE_ENABLED=1") as error:
        check.require_disturbance(object())
    assert "disturbance.enabled=False" in str(error.value)
    assert len(calls) == 5
    assert pauses == [2.0] * 4
