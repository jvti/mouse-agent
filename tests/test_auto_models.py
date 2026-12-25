"""model_config.add_for_keys: a model in models.json for each API key, once, with what the service lists."""
import json
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "daemon"))
import model_config as M  # noqa: E402
import plugin  # noqa: E402

d = Path(tempfile.mkdtemp())
M.AUTO_PATH = d / "auto.json"
path = d / "models.json"
path.write_text(json.dumps({"gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "x"}}))
for var in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
    plugin.set_secret(var, "")
plugin.set_secret("GEMINI_API_KEY", "g")
plugin.set_secret("GROQ_API_KEY", "q1,q2")
listed = {"groq": {"openai/gpt-oss-120b", "openai/gpt-oss-20b", "whisper-large-v3"},
          "openrouter": {"some/model", "openai/gpt-oss-20b:free"}}
asked = []
M._listed = lambda preset, key: asked.append((preset["name"], key)) or listed.get(preset["name"])

assert M.add_for_keys(path) == ["groq"], "gemini has a model already; openrouter has no key"
entries = json.loads(path.read_text())
assert entries["groq"]["model"] == "openai/gpt-oss-120b" and entries["groq"]["fallbacks"] == ["openai/gpt-oss-20b"]
assert entries["groq"]["api_key_env"] == "GROQ_API_KEY" and entries["groq"]["vision"] is False
assert asked == [("groq", "q1")]
assert "groq" in M.load_models(path), "the service can load it"

# Removed by the user: not added again.
del entries["groq"]
path.write_text(json.dumps(entries))
assert M.add_for_keys(path) == []
# A new key later: added then, with the free model the service lists now.
plugin.set_secret("OPENROUTER_API_KEY", "o")
assert M.add_for_keys(path) == ["openrouter"]
assert json.loads(path.read_text())["openrouter"]["model"] == "openai/gpt-oss-20b:free"
# The service didn't answer: nothing, and tried again next time.
M.AUTO_PATH.unlink()
path.write_text("{}")
listed.clear()
plugin.set_secret("GEMINI_API_KEY", "")
assert M.add_for_keys(path) == [] and not M.AUTO_PATH.exists()
print("auto models: ok")
