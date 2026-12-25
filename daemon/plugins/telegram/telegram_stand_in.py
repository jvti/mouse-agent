"""Mouse Agent chats in Telegram in the user's place, until told to stop: telegram_api.py does the work."""

import telegram_api
from plugin import Plugin
from i18n import tr

NAMED = {"type": "object", "required": ["name"], "properties": {
    "name": telegram_api.CHAT, "spellings": telegram_api.SPELLINGS}}
MODES = {"as_me": "از زبان خودت", "introduce": "با معرفی خودم به‌عنوان دستیارت"}


class Tool(Plugin):
    title = "چت کردن به جای من در تلگرام"
    description = (
        "Stand in for the user in Telegram: from now on new messages in the chosen chats are answered by themselves, "
        "from the user's account, until stop (or hours pass). The user approves the start once; the replies then go "
        "unasked. mode: as_me when they want you to write as them («از زبان من», «جوری که نفهمن», «مثل خودم»), "
        "introduce when they want you to say you are their assistant («خودتو معرفی کن», «بگو دستیارمی»); when they "
        "didn't say, judge from how they put it, and as_me for a plain «به جای من جواب بده». Put everything they said "
        "about what to say, tone, what to tell people (e.g. «بگو سر کارم») in instructions, in their words. chats: the "
        "chats they named; everyone: all private chats with their contacts («با همه»), with except. Groups only when "
        "named. voice: never unless they want voice messages («ویس بفرست»: auto or always). action status says what "
        "was sent; stop ends it.")
    schema = {"type": "object", "required": ["action"], "properties": {
        "action": {"type": "string", "enum": ["start", "stop", "status"]},
        "chats": {"type": "array", "items": NAMED, "maxItems": 20},
        "everyone": {"type": "boolean"},
        "except": {"type": "array", "items": NAMED, "maxItems": 20},
        "mode": {"type": "string", "enum": ["as_me", "introduce"]},
        "instructions": {"type": "string"},
        "hours": {"type": "number", "minimum": 0.1, "maximum": 72,
                  "description": "only when the user gave a time; else until they say stop"},
        "voice": {"type": "string", "enum": ["never", "auto", "always"]},
    }}
    icon = "🤝"
    needs = ("life",)
    confirm = True
    always_ask = True
    did = "شروع چت کردن به جای تو در تلگرام"

    @classmethod
    def missing(cls):
        return ([] if telegram_api.available() else ["telethon"]) + \
            ([] if telegram_api.asks_first() else ["a restart of the service"])

    def status(self, args):
        return {"start": "🤝 چت به جای تو در تلگرام", "stop": "🤝 تمام کردن چت به جای تو"}.get(args.get("action"), "🤝 تلگرام")

    def approval(self, args):
        if args.get("action") != "start":
            return None
        tg = telegram_api.get()
        names = [tg.title(c.get("name", ""), c.get("spellings")) for c in args.get("chats") or []]
        where = tr("، ").join(tr("«{name}»", name=n) for n in names)
        if args.get("everyone"):
            where = tr("همهٔ چت‌های خصوصی با مخاطب‌هات") + (tr(" و {more}", more=where) if where else "")
        mode = tr(MODES.get(args.get("mode"), MODES["as_me"]))
        question = tr("از الان تو تلگرام به جای تو با {where} چت کنم، {mode}؟", where=where or "?", mode=mode)
        detail = []
        if args.get("except"):
            detail.append("except: " + ", ".join(tg.title(c.get("name", ""), c.get("spellings")) for c in args["except"]))
        if args.get("instructions"):
            detail.append(f"instructions: {args['instructions']}")
        detail.append(f"until: {args['hours']:g} h" if args.get("hours") else "until: you say stop")
        if args.get("voice") in ("auto", "always"):
            detail.append(f"voice messages: {args['voice']}")
        return question, "\n".join(detail)

    def run(self, args):
        tg = telegram_api.get(self.ctx.life.agent)
        action = args.get("action")
        if action == "stop":
            return tg.stand_in_stop()
        if action == "status":
            return tg.stand_in_status()
        if action != "start":
            raise ValueError("action is start, stop or status")
        chats = [tg.find(c["name"], c.get("spellings")) for c in args.get("chats") or []]
        except_ = [tg.find(c["name"], c.get("spellings")) for c in args.get("except") or []]
        if any(c["kind"] == "channel" for c in chats):
            raise ValueError("a channel can't be answered in; name people or groups")
        mode = args.get("mode") if args.get("mode") in telegram_api.MODES else "as_me"
        voice = args.get("voice") if args.get("voice") in ("never", "auto", "always") else "never"
        return tg.stand_in_start(chats, bool(args.get("everyone")), except_, mode, args.get("instructions", ""),
                                 float(args.get("hours") or 0), voice)
