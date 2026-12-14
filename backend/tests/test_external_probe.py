import socket
from threading import Thread
from time import monotonic, sleep

import pytest
import uvicorn
from external_api_v1_fixture import TEST_KEY, app

from slotagent.api.external_probe import ProbeError, TrialRequest, probe_agent_v1


@pytest.fixture(scope="module")
def endpoint():
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 5
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.01)
            assert server.started, "Local FastAPI fixture failed to start"
            yield f"http://127.0.0.1:{port}/v1/agent"
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()


def test_probe_accepts_missing_usage_and_trace(endpoint):
    request = TrialRequest(trial_id=27, input="배포 상태 확인")
    result = probe_agent_v1(endpoint, TEST_KEY, request)

    assert result.model_dump(exclude_unset=True) == {
        "trial_id": 27,
        "output": "배포 상태 확인",
        "agent_version": "local-test-v1",
    }
    assert result.usage is None and result.trace is None


@pytest.mark.parametrize(
    ("path", "key", "timeout", "code", "status"),
    [
        ("", "invalid-key", 5, "authentication_failed", 401),
        ("/slow", TEST_KEY, 0.1, "timeout", None),
        ("/invalid-response", TEST_KEY, 5, "invalid_response", 200),
    ],
)
def test_probe_distinguishes_http_failures(endpoint, path, key, timeout, code, status):
    with pytest.raises(ProbeError) as error:
        probe_agent_v1(endpoint + path, key, TrialRequest(trial_id=27, input="check"), timeout_sec=timeout)

    assert (error.value.code, error.value.status_code) == (code, status)


def test_probe_rejects_non_loopback_url():
    with pytest.raises(ProbeError, match="invalid_endpoint"):
        probe_agent_v1("https://example.test/v1/agent", TEST_KEY, TrialRequest(trial_id=27, input="check"))
