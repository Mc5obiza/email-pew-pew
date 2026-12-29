import pytest

from helper.llm import NVIDIA_BASE_URL, OPENROUTER_BASE_URL, get_llm


pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch) -> None:
    for name in (
        "NVIDIA_API_KEY",
        "NVIDIA_API",
        "NVIDIA_MODEL",
        "OPENROUTER_API_KEY",
        "OPENROUTER_MODEL",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("name", ["NVIDIA_API_KEY", "NVIDIA_API"])
def test_nvidia_is_preferred_when_its_key_is_set(monkeypatch, name) -> None:
    monkeypatch.setenv(name, "nvidia-key")
    monkeypatch.setenv("OPENAI_API_KEY", "openrouter-key")

    llm = get_llm()

    assert llm.openai_api_base == NVIDIA_BASE_URL
    assert llm.openai_api_key.get_secret_value() == "nvidia-key"
    assert llm.extra_body == {"chat_template_kwargs": {"enable_thinking": False}}


def test_every_nvidia_client_shares_one_rate_limiter(monkeypatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY", "nvidia-key")

    assert get_llm().rate_limiter is get_llm().rate_limiter is not None


def test_openrouter_is_used_without_an_nvidia_key(monkeypatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "openrouter-key")

    llm = get_llm()

    assert llm.openai_api_base == OPENROUTER_BASE_URL
    assert llm.openai_api_key.get_secret_value() == "openrouter-key"


def test_missing_keys_are_reported() -> None:
    with pytest.raises(ValueError, match="NVIDIA_API_KEY"):
        get_llm()
