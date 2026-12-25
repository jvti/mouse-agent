"""Mouse Agent in English, and in both languages: what the models are told, what the user sees, and which voice reads.
Each language is a setting read at start, so each case runs in a process of its own."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(code, **env):
    """code in a fresh Python with these settings; what it prints."""
    with tempfile.TemporaryDirectory() as home:
        settings = {k: v for k, v in os.environ.items() if not k.startswith("MOUSE_AGENT_")}
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                              cwd=ROOT / "daemon", env={**settings, "XDG_CONFIG_HOME": home, "XDG_STATE_HOME": home,
                                                        **{f"MOUSE_AGENT_{k}": v for k, v in env.items()}})
    assert done.returncode == 0, done.stderr[-3000:]
    return done.stdout.strip()


# Persian, the default: nothing changes.
out = json.loads(run("""
import json, prompts, i18n, approvals
print(json.dumps([prompts.SYSTEM_PROMPT, prompts.persona(), prompts.TALK_RULES, prompts.REPLY_STYLE, prompts.STT_PROMPT,
                  i18n.tr("✓ انجام شد"), prompts.language_of("hello there")]))
"""))
assert "reply in informal Persian" in out[0] and "spoken Persian (محاوره‌ای)" in out[1] and "User: سلام" in out[2]
assert "User: hi" not in out[2] and "spoken Persian" in out[3] and "Persian script" in out[4]
assert out[5] == "✓ انجام شد" and out[6] == "fa"
print("persian ok")

# English.
out = json.loads(run("""
import json, prompts, i18n, approvals, settings
print(json.dumps([prompts.SYSTEM_PROMPT, prompts.persona(), prompts.TALK_RULES, prompts.REPLY_STYLE, prompts.STT_PROMPT,
                  i18n.tr("✓ انجام شد"), i18n.tr("دانلود {name} تموم شد.", name="a.iso"), prompts.SAID_NO["en"],
                  settings.UI_LANGUAGE, settings.SHOWN_NAME, prompts.spoken_now(),
                  approvals.approval({}, "run_command", {"command": "ls", "ask": "Shall I list your files?"}),
                  approvals.approval({}, "run_command", {"command": "ls"})[0],
                  bool(prompts.CLAIMED.search("Done, I've opened Firefox."))]))
""", LANGUAGE="en", GENDER="female"))
system, persona, talk, style, stt, done, download, no, ui, name, now, asked, plain_ask, claimed = out
assert "reply in casual English" in system and "Persian" not in system.split("reply in")[1][:40]
assert "casual spoken English" in persona and "محاوره" not in persona and "how lovely" in persona, persona[-800:]
assert "User: hi" in talk and "User: سلام" not in talk and "in English>" in talk
assert "casual spoken English" in style and "in English" in stt and "Persian script" not in stt
assert done == "✓ Done" and download == "The download a.iso finished." and no == "Okay, I didn't do it."
assert ui == "en" and name == "Mouse Agent" and ("am," in now or "pm," in now) and "ساعت" not in now
assert asked == ["Shall I list your files?", "ls"], asked
assert plain_ask == "Shall I run this command?" and claimed
print("english ok")

# Both: the language of each message.
out = json.loads(run("""
import json, prompts, i18n, tool_runner
print(json.dumps([prompts.SYSTEM_PROMPT, prompts.persona(), prompts.TALK_RULES, prompts.STT_PROMPT,
                  prompts.language_of("open firefox please"), prompts.language_of("فایرفاکس رو باز کن"),
                  prompts.language_of(""), i18n.tr("✓ انجام شد")]))
""", LANGUAGE="auto"))
system, persona, talk, stt, en, fa, empty, done = out
assert "language of the user's last command" in system and "You speak Persian and English" in persona
assert "User: سلام" in talk and "User: hi" in talk and "Persian or English" in stt
assert (en, fa, empty, done) == ("en", "fa", "fa", "✓ انجام شد"), out[4:]
print("auto ok")

# The box in English while Mouse Agent talks Persian, and the old empty setting, which meant both.
assert run("import settings; print(settings.LANGUAGE, settings.UI_LANGUAGE)", UI_LANGUAGE="en") == "fa en"
assert run("import settings, voice; print(settings.LANGUAGE, repr(voice.LANGUAGE))", LANGUAGE="") == "auto ''"
assert run("import voice; print(voice.LANGUAGE)", LANGUAGE="EN") == "en"
print("settings ok")

# The settings window starts some of these programs itself, without the service's environment: they read the env file.
with tempfile.TemporaryDirectory() as home:
    (Path(home) / "mouse-agent").mkdir()
    (Path(home) / "mouse-agent" / "env").write_text("MOUSE_AGENT_UI_LANGUAGE=en\n")
    clean = {k: v for k, v in os.environ.items() if not k.startswith("MOUSE_AGENT_")}
    said = subprocess.run([sys.executable, "-c", "from i18n import tr; print(tr('کد درست نیست'))"], cwd=ROOT / "daemon",
                          capture_output=True, text=True, env={**clean, "XDG_CONFIG_HOME": home}).stdout.strip()
    assert said == "The code is wrong", said
print("env file ok")

# English replies are read by an English voice, of Mouse Agent's gender; Persian ones as before.
out = json.loads(run("""
import json, asyncio, online_voice
from types import SimpleNamespace
heard = []
class Voice:
    name, file, key = "edge", "mp3", None
    voices = [("fa-IR-FaridNeural", "فرید (مرد)"), ("fa-IR-DilaraNeural", "دلارا (زن)")]
    voices_en = [("en-US-AndrewNeural", "Andrew (مرد)"), ("en-US-AvaNeural", "Ava (زن)")]
    voice_setting, voice_setting_en, models, model_setting = "MOUSE_AGENT_EDGE_VOICE", "MOUSE_AGENT_EDGE_VOICE_EN", [], None
    async def make(self, text, who, model):
        heard.append(who)
        return b"x"
online_voice._with_keys = lambda voice, model, make: make(voice)
import tempfile, os
path = os.path.join(tempfile.mkdtemp(), "a.mp3")
online_voice.say(Voice(), "Your Wi-Fi is connected.", path)
online_voice.say(Voice(), "وای‌فای وصله.", path)
os.environ["MOUSE_AGENT_EDGE_VOICE_EN"] = "en-US-AndrewNeural"
online_voice.say(Voice(), "It's done.", path)
print(json.dumps(heard))
""", LANGUAGE="auto", GENDER="female"))
assert out == ["en-US-AvaNeural", "fa-IR-FaridNeural", "en-US-AndrewNeural"], out
print("english voice ok")

# Yes and no in English.
out = json.loads(run("""
import json, approvals
print(json.dumps([approvals.is_yes(a) for a in ("yes", "sure, go ahead", "ok do it", "yes but not there", "no")] +
                 [approvals.is_no(a) for a in ("no", "nope", "don't", "no, put it in Downloads")]))
"""))
assert out == [True, True, True, False, False, True, True, True, False], out
print("yes and no ok")

# The extension's i18n.js: English from the env file, Persian without it.
gjs = shutil.which("gjs")
if gjs:
    with tempfile.TemporaryDirectory() as home:
        ext = Path(home) / "ext"
        shutil.copytree(ROOT / "extension" / "mouse-agent@local", ext)
        (ext / "i18n").mkdir()
        shutil.copy(ROOT / "i18n" / "en.json", ext / "i18n" / "en.json")
        (Path(home) / "mouse-agent").mkdir()
        check = ext / "check.js"
        check.write_text("import {_, digits} from './i18n.js';\n"
                         "print(JSON.stringify([_('کپی جواب'), _('{count} پلاگین', {count: digits(3)}), "
                         "_('Kore (زن، چندزبانه)'), _('nothing Persian')]));\n")

        def js(env_text):
            (Path(home) / "mouse-agent" / "env").write_text(env_text)
            done = subprocess.run([gjs, "-m", str(check)], capture_output=True, text=True, timeout=60,
                                  env={**os.environ, "XDG_CONFIG_HOME": home})
            assert done.returncode == 0, done.stderr
            return json.loads(done.stdout)
        assert js("MOUSE_AGENT_LANGUAGE=en\n") == ["Copy reply", "3 plugins", "Kore (female, multilingual)", "nothing Persian"]
        assert js("MOUSE_AGENT_LANGUAGE=en\nMOUSE_AGENT_UI_LANGUAGE=fa\n")[:2] == ["کپی جواب", "۳ پلاگین"]
        assert js("")[0] == "کپی جواب"
    print("extension ok")

print("language: ok")
