import pytest, generator

@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(generator, "KEY_FILE", str(tmp_path / "none"))
