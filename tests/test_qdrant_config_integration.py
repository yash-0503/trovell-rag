import io
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from trovell import config, setup
from trovell.adapters import QdrantAdapter, _qdrant_options

KEYS = ("QDRANT_API_KEY", "QDRANT_HTTPS", "QDRANT_TIMEOUT")
AMBIENT = {
    "QDRANT_API_KEY": "ambient-key",
    "QDRANT_HTTPS": "true",
    "QDRANT_TIMEOUT": "45",
}


@pytest.fixture(autouse=True)
def clean_qdrant_env(monkeypatch):
    for key in KEYS:
        # Register restoration even when the key starts out absent, because
        # load_env_file writes directly to os.environ.
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    monkeypatch.setattr(config, "_SHELL_ENV", config._SHELL_ENV - frozenset(KEYS))
    monkeypatch.setattr(config, "_DOTENV_KEYS", set(config._DOTENV_KEYS))


def set_shell(monkeypatch, **values):
    for key, value in values.items():
        monkeypatch.setenv(key, value)
        monkeypatch.setattr(config, "_SHELL_ENV", config._SHELL_ENV | frozenset({key}))


def write_env(path, values):
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    return path


@pytest.mark.parametrize("supplied", [
    {},
    {key: "" for key in KEYS},
    {key: "   " for key in KEYS},
    {key: None for key in KEYS},
])
def test_supplied_configuration_does_not_use_ambient_values(monkeypatch, tmp_path, supplied):
    from trovell.cli import _probe_vector_db

    other = write_env(tmp_path / "other.env", AMBIENT)
    config.load_env_file(other)
    assert os.environ["QDRANT_API_KEY"] == "ambient-key"

    values = {"VECTOR_DB": "qdrant", "QDRANT_HOST": "chosen.example", "QDRANT_PORT": "6333"}
    values.update(supplied)
    with patch("trovell.adapters.QdrantClient") as client:
        setup.store_from_values(values)
    client.assert_called_once_with(host="chosen.example", port=6333)
    with patch("qdrant_client.QdrantClient") as client:
        ok, _ = _probe_vector_db(values)
    assert ok
    client.assert_called_once_with(host="chosen.example", port=6333)


def test_supplied_configuration_is_not_mixed_with_ambient_values(monkeypatch):
    for key, value in AMBIENT.items():
        monkeypatch.setenv(key, value)
    assert _qdrant_options({"QDRANT_TIMEOUT": " 12 "}) == {"timeout": 12}
    assert _qdrant_options() == {"api_key": "ambient-key", "https": True, "timeout": 45}


@pytest.mark.parametrize("false_value", ["0", "false", "FALSE", " no ", "off"])
def test_api_key_with_https_disabled_is_refused(monkeypatch, false_value):
    from trovell.cli import _probe_vector_db

    values = {
        "VECTOR_DB": "qdrant",
        "QDRANT_API_KEY": "test-secret-é",
        "QDRANT_HTTPS": false_value,
    }
    with patch("trovell.adapters.QdrantClient") as client:
        with pytest.raises(ValueError, match="QDRANT_HTTPS") as error:
            QdrantAdapter("localhost", connection_values=values)
    client.assert_not_called()
    assert "test-secret-é" not in str(error.value)

    with patch("qdrant_client.QdrantClient") as client:
        ok, detail = _probe_vector_db(values)
    assert not ok
    assert "unencrypted HTTP" in detail
    client.assert_not_called()

    for key, value in values.items():
        monkeypatch.setenv(key, value)
    with patch("trovell.adapters.QdrantClient") as client:
        with pytest.raises(ValueError, match="QDRANT_HTTPS"):
            QdrantAdapter("localhost")
    client.assert_not_called()


@pytest.mark.parametrize("https", [None, "", "true", "1"])
def test_api_key_uses_encrypted_connection_in_real_client(https):
    values = {"QDRANT_API_KEY": "test-key"}
    if https is not None:
        values["QDRANT_HTTPS"] = https
    options = _qdrant_options(values)
    from qdrant_client.qdrant_remote import QdrantRemote

    remote = QdrantRemote(host="qdrant.example", port=6333, check_compatibility=False, **options)
    try:
        assert remote._scheme == "https"
    finally:
        remote.close()


def test_http_is_still_allowed_without_an_api_key():
    assert _qdrant_options({"QDRANT_API_KEY": "  ", "QDRANT_HTTPS": "false"}) == {"https": False}
    assert _qdrant_options({"QDRANT_HTTPS": "0"}) == {"https": False}


def test_transport_check_uses_effective_shell_overrides(monkeypatch):
    values = {"QDRANT_API_KEY": "file-key", "QDRANT_HTTPS": "true"}
    set_shell(monkeypatch, QDRANT_HTTPS="false")
    with pytest.raises(ValueError, match="unencrypted HTTP"):
        _qdrant_options(values)

    values["QDRANT_HTTPS"] = "false"
    set_shell(monkeypatch, QDRANT_HTTPS="true")
    assert _qdrant_options(values) == {"api_key": "file-key", "https": True}


def test_qdrant_settings_defaults_and_typed_values(monkeypatch, tmp_path):
    for key in KEYS:
        assert config.DEFAULTS[key] == ""
    defaults = config.get_settings()
    assert defaults.qdrant_api_key == ""
    assert defaults.qdrant_https is None
    assert defaults.qdrant_timeout is None

    config.load_env_file(write_env(tmp_path / "settings.env", AMBIENT))
    settings = config.get_settings()
    assert settings.qdrant_api_key == "ambient-key"
    assert settings.qdrant_https is True
    assert settings.qdrant_timeout == 45

    monkeypatch.setenv("QDRANT_API_KEY", "")
    monkeypatch.setenv("QDRANT_HTTPS", "off")
    assert config.get_settings().qdrant_https is False
    assert config.redacted_settings()["qdrant_api_key"] == ""


def test_qdrant_key_is_redacted(monkeypatch):
    monkeypatch.setenv("QDRANT_API_KEY", "test-secret")
    assert config.SECRET_FIELDS["qdrant_api_key"] == "QDRANT_API_KEY"
    assert "QDRANT_API_KEY" in config.secret_keys()
    assert config.redacted_settings()["qdrant_api_key"] == "***set***"
    assert setup.redact({"QDRANT_API_KEY": "test-secret"}) == {
        "QDRANT_API_KEY": "set (hidden)"
    }


@pytest.mark.parametrize("include_key", [True, False])
def test_doctor_reports_whether_qdrant_key_is_set(tmp_path, include_key):
    values = {
        "VECTOR_DB": "qdrant",
        "QDRANT_TIMEOUT": "20",
        "LOCAL_DB_PATH": str(tmp_path / "local.db"),
    }
    if include_key:
        values["QDRANT_API_KEY"] = "doctor-test-secret"
    env_file = write_env(tmp_path / "doctor.env", values)
    env = {k: v for k, v in os.environ.items() if k not in KEYS}
    env.update({
        "RAG_INGEST_ENV": str(env_file),
        "COLUMNS": "200",
        "NO_COLOR": "1",
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
    })
    result = subprocess.run(
        [sys.executable, "-m", "trovell.cli", "doctor", "--env", str(env_file), "--skip-remote"],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )
    output = result.stdout + result.stderr
    lines = [line for line in output.splitlines() if "qdrant_api_key" in line]
    assert lines, output
    assert ("***set***" if include_key else "not set") in lines[0]
    assert "doctor-test-secret" not in output


def run_qdrant_wizard(monkeypatch, tmp_path, answers, existing=None, store="qdrant"):
    import typer
    from rich.console import Console

    buf = io.StringIO()
    console = Console(file=buf, width=160, color_system=None)
    monkeypatch.setattr(setup, "_menu", lambda *args, **kwargs: store)
    monkeypatch.setattr(setup, "detect_environment", lambda: setup.Environment())
    monkeypatch.setattr(setup, "brand", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        setup._Wizard, "sections", lambda self: [self.ask_store]
    )
    monkeypatch.setattr(setup, "_review_loop", lambda *args, **kwargs: True)
    monkeypatch.setattr(setup, "_offer_actions", lambda *args, **kwargs: None)
    verified = []
    monkeypatch.setattr(setup, "verify", lambda values: verified.append(dict(values)) or [])

    real_prompt = typer.prompt
    pending = iter(["localhost", "6333", *answers] if store == "qdrant" else answers)
    hidden = {}

    def prompt(text, *args, **kwargs):
        hidden[text] = (kwargs.get("hide_input", False), kwargs.get("show_default", True))
        answer = next(pending)
        with patch("sys.stdin", io.StringIO(answer + "\n")):
            return real_prompt(text, *args, **kwargs)

    monkeypatch.setattr(typer, "prompt", prompt)
    target = tmp_path / "wizard.env"
    code = setup.run_wizard(
        target,
        defaults=config.DEFAULTS,
        existing=existing or {},
        console=console,
        err_console=console,
    )
    assert code == 0, buf.getvalue()
    written = config.read_env_file(target)
    assert len(verified) == 1
    return written, verified[0], buf.getvalue(), hidden


def test_wizard_writes_and_verifies_qdrant_options(monkeypatch, tmp_path):
    written, verified, output, hidden = run_qdrant_wizard(
        monkeypatch, tmp_path, ["wizard-secret", "true", "30"]
    )
    for values in (written, verified):
        assert values["QDRANT_API_KEY"] == "wizard-secret"
        assert values["QDRANT_HTTPS"] == "true"
        assert values["QDRANT_TIMEOUT"] == "30"
    assert hidden["Qdrant API key (optional)"] == (True, False)
    assert _qdrant_options(verified) == {"api_key": "wizard-secret", "https": True, "timeout": 30}


def test_wizard_blank_answers_preserve_existing_options_without_showing_key(
    monkeypatch, tmp_path
):
    existing = {
        "VECTOR_DB": "qdrant",
        "QDRANT_API_KEY": "existing-secret",
        "QDRANT_HTTPS": "true",
        "QDRANT_TIMEOUT": "15",
    }
    written, _, output, _ = run_qdrant_wizard(
        monkeypatch, tmp_path, ["", "", ""], existing=existing
    )
    for key in KEYS:
        assert written[key] == existing[key]
    assert "existing-secret" not in output


def test_wizard_blank_answers_leave_optional_settings_unset(monkeypatch, tmp_path):
    written, verified, _, _ = run_qdrant_wizard(monkeypatch, tmp_path, ["", "", ""])
    for key in KEYS:
        assert key not in written
        assert key not in verified


def test_wizard_reprompts_for_invalid_qdrant_options(monkeypatch, tmp_path):
    written, _, output, _ = run_qdrant_wizard(
        monkeypatch, tmp_path, ["", "maybe", "false", "0", "25"]
    )
    assert written["QDRANT_HTTPS"] == "false"
    assert written["QDRANT_TIMEOUT"] == "25"
    assert "QDRANT_HTTPS must be one of" in output
    assert "QDRANT_TIMEOUT must be a positive whole number" in output


def test_wizard_shows_error_for_api_key_over_http(monkeypatch, tmp_path):
    _, verified, output, _ = run_qdrant_wizard(
        monkeypatch, tmp_path, ["wizard-secret", "false", ""]
    )
    assert "unencrypted HTTP" in output
    assert "wizard-secret" not in output
    with pytest.raises(ValueError, match="unencrypted HTTP"):
        _qdrant_options(verified)


@pytest.mark.parametrize("store,answers", [("sqlite", []), ("pgvector", ["postgresql://localhost/db"])])
def test_wizard_drops_qdrant_options_when_switching_store(
    monkeypatch, tmp_path, store, answers
):
    written, _, _, _ = run_qdrant_wizard(
        monkeypatch, tmp_path, answers,
        existing={"VECTOR_DB": "qdrant", **AMBIENT}, store=store,
    )
    for key in KEYS:
        assert key not in written


def test_wizard_review_hides_qdrant_key():
    sections = setup._review_sections({"VECTOR_DB": "qdrant", **AMBIENT})
    text = str(sections)
    assert "ambient-key" not in text
    assert "set (hidden)" in text
    assert "Other" not in [name for name, _ in sections]


def test_configure_supports_qdrant_options_and_masks_key(tmp_path):
    from typer.testing import CliRunner

    from trovell import cli

    target = write_env(tmp_path / "configure.env", {"VECTOR_DB": "qdrant"})
    runner = CliRunner()
    for key, value in AMBIENT.items():
        result = runner.invoke(
            cli.app, ["configure", "--key", key, "--value", value, "--env", str(target)]
        )
        assert result.exit_code == 0, result.output
        assert "ambient-key" not in result.output
    saved = config.read_env_file(target)
    for key, value in AMBIENT.items():
        assert saved[key] == value


def test_validate_reports_unsafe_or_invalid_qdrant_options():
    from trovell import cli

    problems = cli._validate({
        "VECTOR_DB": "qdrant", "QDRANT_API_KEY": "test-secret", "QDRANT_HTTPS": "false",
    })
    assert any("unencrypted HTTP" in problem for problem in problems)
    assert "test-secret" not in str(problems)
    assert not [
        p for p in cli._validate({"VECTOR_DB": "sqlite", "QDRANT_TIMEOUT": "bad"})
        if "QDRANT" in p
    ]


def test_invalid_qdrant_settings_do_not_prevent_reading_settings(monkeypatch):
    monkeypatch.setenv("QDRANT_HTTPS", "maybe")
    monkeypatch.setenv("QDRANT_TIMEOUT", "-3")
    settings = config.get_settings()
    assert settings.qdrant_https is None
    assert settings.qdrant_timeout is None
    with pytest.raises(ValueError, match="QDRANT_HTTPS"):
        _qdrant_options()


def test_public_resolver_precedence(monkeypatch):
    assert "resolve_str" in config.__all__
    monkeypatch.setenv("QDRANT_TIMEOUT", "45")
    assert config.resolve_str("QDRANT_TIMEOUT") == "45"
    assert config.resolve_str("QDRANT_TIMEOUT", {}) == ""
    assert config.resolve_str("QDRANT_TIMEOUT", {"QDRANT_TIMEOUT": "10"}) == "10"
    assert config.resolve_str("QDRANT_HOST", {}) == config.DEFAULTS["QDRANT_HOST"]
    assert config.resolve_str("TROVELL_UNKNOWN_TEST_KEY", {}) == ""

    set_shell(monkeypatch, QDRANT_TIMEOUT=" 90 ")
    assert config.resolve_str("QDRANT_TIMEOUT", {"QDRANT_TIMEOUT": "10"}) == "90"
    assert config.resolve_str("QDRANT_TIMEOUT", {}) == "90"

    monkeypatch.setenv("QDRANT_TIMEOUT", "  ")
    assert config.resolve_str("QDRANT_TIMEOUT", {"QDRANT_TIMEOUT": "10"}) == "10"
    monkeypatch.delenv("QDRANT_TIMEOUT")
    assert config.resolve_str("QDRANT_TIMEOUT", {}) == ""


def test_adapter_delegates_precedence_to_public_resolver(monkeypatch):
    calls = []

    def resolve(name, values=None):
        calls.append((name, values))
        return ""

    values = {"VECTOR_DB": "qdrant"}
    monkeypatch.setattr(config, "resolve_str", resolve)
    assert _qdrant_options(values) == {}
    assert [name for name, _ in calls] == list(KEYS)
    assert all(seen is values for _, seen in calls)


def test_shell_precedence_in_a_fresh_process(tmp_path):
    default = write_env(tmp_path / "default.env", AMBIENT)
    chosen = write_env(tmp_path / "chosen.env", {"QDRANT_TIMEOUT": "10"})
    env = {k: v for k, v in os.environ.items() if k not in KEYS}
    env.update({
        "RAG_INGEST_ENV": str(default),
        "QDRANT_TIMEOUT": "80",
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
    })
    code = (
        "import json, sys; from pathlib import Path; "
        "from trovell import config; "
        "print(json.dumps(config.qdrant_connection_options("
        "config.read_env_file(Path(sys.argv[1])))))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, str(chosen)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    import json

    assert json.loads(result.stdout) == {"timeout": 80}
