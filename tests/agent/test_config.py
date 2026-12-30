import os
import sys

from keysdetc.agent.config import AgentConfig


def load(tmp_path, text):
    p = tmp_path / "agent.yaml"
    p.write_text(text)
    return AgentConfig.load(p)


def test_relative_cert_path_is_resolved_next_to_agent_yaml(tmp_path):
    cfg = load(tmp_path, "tls_verify: cert.pem\n")
    assert cfg.tls_verify == str(tmp_path.resolve() / "cert.pem")


def test_absolute_path_and_booleans_are_left_alone(tmp_path):
    absolute = str(tmp_path / "ca" / "x.pem")
    assert load(tmp_path, f"tls_verify: '{absolute}'\n").tls_verify == absolute
    assert load(tmp_path, "tls_verify: true\n").tls_verify is True
    assert load(tmp_path, "tls_verify: false\n").tls_verify is False


def test_environment_variables_are_expanded(tmp_path, monkeypatch):
    monkeypatch.setenv("KSD_TEST_DIR", str(tmp_path))
    ref = "%KSD_TEST_DIR%" if sys.platform == "win32" else "$KSD_TEST_DIR"
    cfg = load(tmp_path, f"tls_verify: '{ref}{os.sep}ca.pem'\n")
    assert cfg.tls_verify == str(tmp_path / "ca.pem")


def test_unknown_setting_is_an_error(tmp_path):
    try:
        load(tmp_path, "server_ulr: x\n")
    except ValueError as e:
        assert "server_ulr" in str(e)
    else:
        raise AssertionError("typo in agent.yaml must be reported")
