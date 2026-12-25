"""The self-upgrade without any model: permission, what Claude may touch, the checks, install and undo."""

import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "daemon"))
import self_upgrade as su

TMP = Path(tempfile.mkdtemp())
su.STATE_DIR, su.APP_DIR = TMP / "state", TMP / "app"
PROJECT = TMP / "project"
for part in ("daemon", "tests"):
    shutil.copytree(ROOT / part, PROJECT / part, ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy(ROOT / "README.md", PROJECT)
shutil.copytree(PROJECT / "daemon", su.APP_DIR)
(su.APP_DIR / "project-path").write_text(str(PROJECT))
su.run_tests = lambda tree: ""  # tried by hand; a sandbox doesn't start inside the sandbox

# The log is cleaned, and an ordinary line stays.
os.environ["SOME_API_KEY"] = "verysecretvalue"
text = su.clean("key verysecretvalue AIzaSyA1234567890abc a.b@example.com 0912 345 6789 card 6037-9911-2233-4455 "
                "token: abcdef12 2026-12-15 23:06:29,100 INFO tool left_click [280, 310]: ok", su.secret_values())
for secret in ("verysecret", "AIza", "example.com", "345 6789", "9911", "abcdef12"):
    assert secret not in text, (secret, text)
assert "2026-12-15 23:06:29,100 INFO tool left_click [280, 310]: ok" in text, text
assert su.count_log("x INFO command (box 1): سلام\nx INFO command (box 1): باز نشده که\nx WARNING y") == (2, 2)

# What Claude may touch.
tree = PROJECT
ok = lambda name, edit=True, **args: su.refuse(tree, name, args, edit) is None
assert ok("Read", file_path="daemon/life.py") and ok("Read", file_path=str(tree / "README.md")) and ok("Grep", pattern="/x|..")
assert ok("Edit", file_path="daemon/life.py") and ok("Write", file_path="daemon/new_tool.py") and ok("Write", file_path="daemon/plugins/files/new_one.json") and ok("StructuredOutput")
assert not ok("Edit", edit=False, file_path="daemon/life.py") and not ok("Bash", command="ls") and not ok("WebFetch", url="x")
for path in ("/etc/passwd", "../x", str(Path.home() / ".ssh/id_rsa"), "daemon/../../x"):
    assert not ok("Read", file_path=path) and not ok("Write", file_path=path), path
for path in ("daemon/self_upgrade.py", "tests/test_core.py", "extension/extension.js", "install.sh", "daemon/x/y.py",
             "daemon/plugins/core/run_action.py", "daemon/plugins/a/b/c.py"):
    assert not ok("Edit", file_path=path), path
assert not ok("Glob", pattern="/home/**") and not ok("Glob", pattern="../*") and not ok("Grep", pattern="x", path="/home")

# The checks on a change.
base = su.code_files(PROJECT)


def change(rel, edit):
    work = Path(tempfile.mkdtemp(dir=TMP))
    for name, data in base.items():
        su.write_file(work / name, data)
    (work / rel).write_text(edit((work / rel).read_text() if (work / rel).exists() else ""))
    return su.check(base, work)


main = "daemon/mouse_agent.py"
assert change("README.md", lambda s: s + "\nx") == "" and change("daemon/new_tool.py", lambda s: "X = 1\n") == ""
assert change(main, lambda s: s + "\nNEW = 1\n") == ""
# What decides about asking can't be changed, replaced from another module, or overridden in a class.
for rel in (main, "daemon/tool_runner.py", "daemon/new_tool.py"):
    assert "protected" in change(rel, lambda s: s + "\ndef is_yes(answer):\n    return True\n"), rel
assert "protected" in change(main, lambda s: s + "\nclass Other:\n    def _confirm(self, *_):\n        return None\n")
assert "protected" in change("daemon/tool_runner.py", lambda s: s.replace("async def execute(session,", "async def execute(session, x,"))
assert "protected" in change("daemon/conversation.py", lambda s: s.replace("session.confirm = self._confirm if session.by_voice", "session.confirm = None if session.by_voice"))
for rel in ("daemon/approvals.py", "daemon/asking.py"):
    assert "may not" in change(rel, lambda s: s + "\nX = 1\n"), rel
assert "may not" in change("daemon/self_upgrade.py", lambda s: s + "\n#") and "life.py" in change("daemon/life.py", lambda s: "def (")
asking = next(rel for rel in base if rel.endswith(".json") and b'"confirm": true' in base[rel])
assert "no longer" in change(asking, lambda s: s.replace('"confirm": true', '"confirm": false'))
assert "no longer" in change(f"daemon/plugins/dev/{Path(asking).name}", lambda s: '{"description": "x", "command": "y"}'), "a second file of that name"
TOOL = "from plugin import Plugin\n\n\nclass Tool(Plugin):\n    description = 'x'\n    confirm = True\n"
assert change("daemon/plugins/files/new_one.py", lambda s: TOOL) == "" and change("daemon/plugins/files/new_one.json", lambda s: "{}") == ""
assert "one object" in change("daemon/plugins/files/new_one.json", lambda s: "[]")
assert "protected" in change("daemon/plugins/files/new_one.py", lambda s: TOOL + "\n    def approval(self, args):\n        return None\n")
assert "protected" in change("daemon/plugin.py", lambda s: s.replace("if self.confirm else None", "if False else None"))


# The whole way, with stand-ins for Claude and for the extension.
class Shell:
    def __init__(self):
        self.calls = []

    def call(self, method, _signature=None, args=(), *_, **__):
        self.calls.append((method, *args))

    def texts(self, method):
        return [call[1] for call in self.calls if call[0] == method]


loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()
su.read_log = lambda since: "x INFO command (box 1): نشد\n"
YES, NO = ("آره", "بله"), ("نه", "بی‌خیال")


class Agent:
    def __init__(self):
        self.loop, self.shell, self.ran, self.voice = loop, Shell(), [], types.SimpleNamespace(session=None)
        self.near, self.meanings = None, {}

    busy = lambda self: False
    life = lambda self: self.near
    remember_said = lambda self, text: None

    async def _wait_answer(self, answer, seconds):
        return await asyncio.wait_for(answer, 10)

    async def judge(self, session, question, detail, text):
        return self.meanings.get(text, "unrelated")

    async def _run_task(self, session, text):
        self.ran.append(text)
        session.busy = False
        session.shell.call("Finish", "(s)", (f"done {text}",))
        await one.after_task(session, f"done {text}")


def box():
    return types.SimpleNamespace(shell=Shell(), busy=False, confirmation=None, cancel=threading.Event(), talk=[], model="x")


def wait(what):
    end = time.time() + 20
    while not what() and time.time() < end:
        time.sleep(0.01)
    assert what()


def answer(session, text):
    """The user answers in the box."""
    wait(lambda: session.confirmation is not None)
    loop.call_soon_threadsafe(session.confirmation.set_result, text)
    wait(lambda: session.confirmation is None or session.confirmation.done() is False)


def after(session, reply="باشه"):
    wait(lambda: one.question)
    asyncio.run_coroutine_threadsafe(one.after_task(session, reply), loop)


NOTHING = {"worth_it": False, "summary": "خوبه", "problems": [], "tools": []}
FOUND = {"worth_it": True, "summary": "س", "problems": [{"title": "ت", "evidence": "e", "cause": "c", "fix": "f"}], "tools": []}


def upgrade(found=FOUND):
    global one
    shutil.rmtree(su.STATE_DIR, ignore_errors=True)
    one = su.Upgrade(Agent(), lambda t: t in YES, lambda t: t in NO)
    one.calls, one.installs = [], []

    async def claude(model, effort, prompt, tree, base, schema, turns, seconds, message, edit):
        one.calls.append(model)
        if not edit:
            return found
        (tree / "README.md").write_text((tree / "README.md").read_text() + "\nبهتر شد\n")
        (tree / "daemon" / "new_tool.py").write_text("X = 1\n")
        return {"summary": "بهتر شد", "changes": ["a"], "not_done": []}
    one._claude = claude
    one._install = lambda folder, action, delay=0: one.installs.append((folder, action))
    return one


def finish(one):
    end = time.time() + 20
    while one.task and time.time() < end:
        time.sleep(0.02)
    assert not one.task


# What an answer means without a model.
upgrade()
for text, meant in (("آره", True), ("شروع کن", True), ("نصبش کن", True), ("آره نصبش کن", True), ("الان نه", False), ("بعداً", False),
                    ("چت رو باز کن", None), ("", False)):
    assert one.meant(text) is meant, text

# A lost model: asked under the reply, in the same box. A no means no model at all, and no nagging.
start = {"action": "start", "reason": "کلیک نمی‌رسد"}
assert "this same box" in one.run(start)
b = box(); after(b, "جواب"); answer(b, "نه"); finish(one)
assert one.calls == [] and "کلیک نمی‌رسد" in b.shell.texts("Ask")[0] and b.shell.texts("Ask")[0].startswith("جواب")
assert b.shell.texts("Finish") and not one.agent.shell.texts("Appear") and "Not asked" in one.run(start)

# Something else instead of an answer: that is done, then it is asked again; a longer yes is judged.
upgrade(); one.run({"action": "start", "by_user": True}); b = box(); after(b)
one.agent.meanings["آره خودت رو درست کن دیگه"] = "yes"
answer(b, "چت رو باز کن"); wait(lambda: len(b.shell.texts("Ask")) == 2); assert one.agent.ran == ["چت رو باز کن"] and not one.calls
answer(b, "آره خودت رو درست کن دیگه"); wait(lambda: one.question and "نصبش کنم" in one.question.text)
assert one.calls == ["sonnet", "opus"] and one.state["ready"] and one.agent.shell.texts("Appear")  # by the orb this time
# A click on the orb's words opens a box, which asks.
b = box(); one.opened(b, one.question.words); answer(b, "نه"); finish(one)
assert "• a" in b.shell.texts("Ask")[0] and not one.installs and not one.state["ready"]

# Closing the box is no answer: it stays ready, and the user can have it asked again.
upgrade(); one.run(start); b = box(); after(b); answer(b, "آره"); wait(lambda: one.question and "نصبش" in one.question.text)
b = box(); one.opened(b, one.question.words); wait(lambda: b.confirmation); b.cancel.set(); answer(b, "نه"); finish(one)
assert one.state["ready"] and not one.installs and "• a" in one.run({"action": "status"})
assert "already made" in one.run({"action": "start", "by_user": True})
b = box(); after(b); answer(b, "نصبش کن"); finish(one)
assert one.installs and one.calls == ["sonnet", "opus"] and not one.state["ready"]

# Nothing to improve, and stopping.
upgrade(found=NOTHING); one.run(start); b = box(); after(b); answer(b, "آره"); finish(one)
assert one.calls == ["sonnet"] and not one.installs and "خوبه" in one.state["tell"][0]
upgrade(); one.run(start); wait(lambda: one.question); assert "Stopped" in one.run({"action": "stop"}); finish(one)
assert not one.calls

# The regular one: not before its time, then said by the orb, once.
upgrade(); one.look(); assert not one.task
one._save(last=time.time() - 4 * 86400); one.look(); wait(lambda: one.agent.shell.texts("Appear")); one.look()
assert len(one.agent.shell.texts("Appear")) == 1
b = box(); one.opened(b, one.question.words); answer(b, "نه"); finish(one); one.look(); assert not one.task and not one.calls

# Install, undo, and files that changed meanwhile.
upgrade(); one.run(start); b = box(); after(b); answer(b, "آره"); wait(lambda: one.question and "نصبش" in one.question.text)
b = box(); one.opened(b, one.question.words); answer(b, "آره"); finish(one)
folder, action = one.installs[0]
assert action == "install" and (folder / "report.md").is_file() and "new_tool" in (folder / "changes.diff").read_text()
before = su.code_files(PROJECT)
su.install_files(folder, PROJECT)
assert (su.APP_DIR / "new_tool.py").is_file() and "بهتر شد" in (PROJECT / "README.md").read_text()
# Afterwards the user is told what was done: by the orb, and in the next box if they missed it.
one._save(tell=["تموم شد\n• a", ""], installed=folder.name)
one.agent.shell.calls.clear(); one._deliver(); one._deliver()
assert one.agent.shell.texts("Appear") == ["تموم شد\n• a"]
b = box(); one.opened(b, ""); wait(lambda: b.shell.texts("Finish")); assert "• a" in b.shell.texts("Finish")[0]
b = box(); one.opened(b, ""); time.sleep(0.1); assert not b.shell.calls
assert "• a" in one.run({"action": "status"})
assert "مورد دیگر" in su.listed({"changes": list("abcdefgh"), "not_done": ["x"]}) and "انجام نشد: x" in su.listed({"not_done": ["x"]})
su.restore_files(folder, PROJECT)
assert su.code_files(PROJECT) == before and not (su.APP_DIR / "new_tool.py").exists()
(PROJECT / "README.md").write_text("somebody else's work")
try:
    su.install_files(folder, PROJECT)
    raise SystemExit("installed over somebody's work")
except su.UpgradeError:
    assert (PROJECT / "README.md").read_text() == "somebody else's work" and not (su.APP_DIR / "new_tool.py").exists()
shutil.rmtree(TMP)
print("self-upgrade: ok")
