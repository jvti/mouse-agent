# Mouse Agent

Press a shortcut and your mouse turns into a Claude agent. A small box appears next to the pointer. Type a command, press Enter, and Claude does it on your desktop, then shows the box again for the next command. Press the shortcut again and the session closes and the mouse is a normal mouse again.

## How it works

```
 ┌──────────── GNOME Shell (extension) ────────────┐        D-Bus         ┌──── mouse-agent daemon (Python) ────┐
 │ shortcut · prompt box · ring around the cursor  │ ── Command(text) ──▶ │ Claude Code session (Agent SDK)     │
 │ screenshots · virtual mouse & keyboard · windows│ ◀─ Screenshot/Click/ │ + computer & accessibility tools    │
 │                                                 │    Key/ListWindows…  │ AT-SPI: reads UIs as text (a11y.py) │
 └─────────────────────────────────────────────────┘ ◀─ Finish(reply) ── └─────────────────────────────────────┘
```

### Hybrid mode: commands first, the mouse last

If a shell command can do the job, Claude uses `run_command` and never touches the GUI. To open a file, folder or project, Claude finds and opens it directly (`find_files`, `open_path`) instead of walking a file manager, and it starts apps with `open_app`. For everything else it first reads the window as text through the Linux accessibility tree (AT-SPI, the same data screen readers use): buttons, fields, menus, each with an id. It acts on them directly with `click_element` / `set_text`. It needs no coordinate guessing, and a filtered read (`query=`) is much cheaper than a screenshot; a full read of a busy window can cost more than one. Screenshots are only used for apps with no useful tree (games, canvases, images or video, AnyDesk, some Electron apps) or when something has to be seen.

| Tool | Does |
|---|---|
| `run_command` | run a bash command (no terminal, up to 5 minutes); root goes through `pkexec`. A command with `sudo`, which can't ask for its password here, is refused before you are asked about it |
| `find_files` / `open_path` | find something in your home folder and open it in its default app |
| `open_app` | start an installed app by name, in English or any language it's translated to (`تقویم`, `calculator`); one slow to start is reported as starting, to check with `list_windows`, not as an error |
| `telegram_open_chat` | opens a Telegram chat by name and checks its header; never sends anything |
| `list_windows` / `activate_window` | list and switch windows |
| `read_ui` | the focused window's elements as text (`query=` to search) |
| `click_element` / `set_text` / `focus_element` | act on an element; uses a real pointer click when the element has no action |
| `click_text` | clicks text on the screen, found by OCR (the system libtesseract; English, and Persian with `tesseract-langpack-fas`). Given the caption of a switch, it toggles the switch: through accessibility when the app has a tree, otherwise by spotting the switch beside the text. Far more accurate than a coordinate from a small model |
| `read_screen` | the screen's text with coordinates, by OCR; a fraction of a screenshot's cost |
| `wait_until` | waits for text on screen, a window, or a command to succeed (or for it to go away), checking every few seconds without using steps |
| `batch` | several of these tools in order in one step; stops at the first error |
| `job_start` / `job_status` / `job_stop` | background commands for long work (builds, downloads); they keep running between commands |
| `clipboard_read` / `clipboard_write` | the clipboard as text |
| `window_action` | close, minimize, maximize, fullscreen, move or resize a window |
| `open_url` / `notify` | open a web address; show a desktop notification |
| `screenshot` / `zoom` / clicks / `type` / `key` / … | screen mode |

Claude models also get Claude Code's own `Read`, `Grep`, `Glob`, `Edit`, `Write`, `WebSearch`, `WebFetch` and `TodoWrite`. Claude models ask before bash commands (and the actions marked `confirm`) only when you gave the command by voice, since what was heard may not be what you said; typed commands run without asking. Models from `models.json` ask either way (`confirm_commands`).

Long tasks stay cheap because each step re-sends the conversation: `batch` turns several steps into one, `read_screen` replaces most screenshots, `wait_until` and the job tools wait without steps, and for `models.json` models only the latest 6 tool results stay whole in the history, and the oldest commands of a session are dropped once it passes about 60,000 characters.

It runs on your **Claude subscription** through your Claude Code login, so there's no API key and no separate bill. Usage counts toward your plan's limits. With a Claude model on, the line under the box shows how much of them is used (5-hour and weekly, and when each starts over), as `/usage` in Claude Code does; from 80% it turns orange. Asking for it uses no tokens. `/status` shows it too.

It works the same on GNOME on Wayland and GNOME on X11 (Xorg): everything that touches the screen goes through GNOME Shell. On Wayland, ordinary apps can't take screenshots, register global shortcuts or move the mouse. Only the compositor can, so those parts live in a GNOME Shell extension. The extension only accepts commands from the process that owns `org.mouseagent.Agent`, and only while a session is open.

## Install

```bash
./install.sh
```

If you've never logged in to Claude Code, run `claude` once and use `/login`.

No model is downloaded by `install.sh`, so running it again is quick. The local models (Gemma through Ollama, Whisper, the Piper voices) are optional: download the ones you want from the settings, where each has its own download button.

On Wayland, GNOME Shell only picks up a new extension after you **log out and back in**. Then run:

```bash
gnome-extensions enable mouse-agent@local
```

## Use

| Action | Key |
|---|---|
| Open the box / close it (ends its session and stops its task) | **Ctrl+Super+A** |
| One more box, for another task at the same time | **Ctrl+Super+N** |
| Go to the next / previous box | **Ctrl+Tab** / **Ctrl+Shift+Tab**, or click it |
| Send a command | Enter |
| Close the open box | Esc, or its ✕ when there are several |
| Call Mouse Agent back after clicking elsewhere | click its orb at the bottom of the screen, or **Ctrl+Super+A** |
| Talk to Mouse Agent while it waits at the bottom | hold **Ctrl+Space**, in any app |
| Turn Mouse Agent fully off (frees the GPU memory) / back on | **Ctrl+Super+Q** |

Off stops both services, the agent and its Ollama, along with any running task or background job. The orb and the boxes go too, as they do whenever the service stops or restarts, since the conversations are in it. It lasts until you press the shortcut again or log in again. Change the key in Settings → Keyboard → Custom Shortcuts. The same from a terminal: `~/.local/share/mouse-agent/mouse-agent-power on|off|status`.

Click anywhere outside the box and it is put away, with what you had typed: Mouse Agent's orb goes to the very bottom of the screen, in front of the window list or a dock if there is one, and waits there like a desktop pet, strolling a little and resting, and playing when the wait gets long (see [Plugins](#plugins)). It stands still when the pointer comes near, and hides while something is full screen. If it is in the way, drag it left or right with the mouse (to another screen too); it rests a little where you drop it and strolls on from there. Replies and questions appear above it, and what it says on its own beside it, where it is; it only comes to the pointer when you click it (or its words) or press the shortcut.

### Several boxes at once

Every box is a session of its own, with its own history, model and half-written message. Give one a task, press **Ctrl+Super+N** and give the next one another; up to 6. They stand in one stack: one is open, the others are folded to a line or two, and a folded box with something new in it has a blue edge. Closing a box ends its session and its task; the others go on. While there are several, the stack stays where it is as long as the pointer is on it or near it, so you can click a box; move further away and it comes along.

- Commands, files, web searches and background jobs of the tasks run side by side. There is one mouse and one keyboard, so a task that needs them keeps them until it ends (or waits for something with `wait_until`), and the next one says ⏳ and waits its turn. While you write in a box, tasks leave the keyboard and mouse alone and go on when you are done.
- When you are writing in one box and another finishes, yours keeps the keyboard.
- What Mouse Agent says on its own comes in a box above the open one, or beside the orb while it waits; call it and both boxes are there. Go to that box and it opens for an answer, and Mouse Agent knows what it had said. Unanswered, it closes by itself after 14 seconds, also when you opened it and left.
- With only running tasks left and the orb at the bottom, Ctrl+Super+A shows the boxes first and closes the open one when pressed again; with a single task it stops it at once. **Ctrl+Super+Q** stops everything.
- Only one local model fits in the GPU: two boxes with the same one take turns, and two different ones make Ollama swap them.

The session keeps its history, so a follow-up like "now close it" works. Ending the session clears the history, but not the memory (below).

### Languages: Persian, English, or both

Mouse Agent talks Persian, English, or both (General → «زبان گفت‌وگو», `MOUSE_AGENT_LANGUAGE` = `fa`, `en` or `auto`). With
`auto` each message is answered in the language it was written or spoken in: speech is heard as Persian or English,
whichever it is, and a reply is read by a voice of its language (Persian by `MOUSE_AGENT_PIPER_VOICE`, English by
`MOUSE_AGENT_PIPER_VOICE_EN`; online, `MOUSE_AGENT_EDGE_VOICE_EN` and `MOUSE_AGENT_GEMINI_VOICE_EN`, by default a voice
of Mouse Agent's gender). Typed answers to its questions count in either language ("yes, do it", «آره انجامش بده»).

The box, the orb's words, the settings window and what Mouse Agent says by itself are in Persian or English too
(«زبان برنامه», `MOUSE_AGENT_UI_LANGUAGE`; by default English when Mouse Agent talks English, else Persian), and an English
box runs from the left. Persian is the key of every text: the service shows `tr("…")` (`daemon/i18n.py`), the extension
`_('…')` (`i18n.js`), and `i18n/en.json` has the English of each, with the same `{placeholders}`; a plugin's title,
question and settings are looked up there too. `tests/test_i18n.py` fails for a text with no English, and
`python3 tests/test_i18n.py --list` prints those. The settings window shows a change of language once it is opened again;
the service needs «اعمال».

### Voice

In the box, **hold space** to talk: the ring turns red while the microphone is on, and when you let go your words appear in the box. Press Enter to send them, or edit them first. A quick tap of space still types a space. Mouse Agent decides for each reply whether to read it aloud too: usually after a spoken command, or when you ask for it (`MOUSE_AGENT_SPEAK`).

While the orb waits at the bottom, hold Ctrl+Space in whatever app you are in: it comes to the pointer with its box and listens until you let go of space. If nothing was said, it goes back down and gives you the keyboard back. In the box Ctrl+Space works too, and starts listening at once. While the orb waits, apps don't get Ctrl+Space (completion in some editors); when no session is open, or the window is full screen, they do. It can be turned off in the settings.

Speech is turned into text by the models.json model itself (Gemma 4 hears audio), so the 4 GB GPU holds one model, all of it, instead of Whisper next to a model squeezed onto the CPU; `MOUSE_AGENT_STT=whisper` goes back to Whisper. The model is loaded when the daemon starts (about 15 s) and stays loaded while it is used, until you turn Mouse Agent off with Ctrl+Super+Q; with `MOUSE_AGENT_KEEP_ALIVE=10m` it would leave the GPU and RAM after 10 minutes without use. The same file caps the server's cache of earlier prompts at 512 MB (`LLAMA_ARG_CACHE_RAM`). `mouse-agent-e4b` is `gemma4:e4b` with every layer on the GPU (`deps/Modelfile.mouse-agent-e4b`); it answers about 3× faster. In Persian (the default) speech is always heard as Persian and replies are read in the Persian voice; see [Languages](#languages-persian-english-or-both) for English. Persian doesn't write its short vowels, so a small model (Homo-GE2PE, on the CPU, about 400 MB of RAM while in use) works out the pronunciation for Piper; words it gets wrong go in `SAY_AS` in `daemon/voice.py`, and Latin names in `LATIN_WORDS`. By default everything runs on this computer, so speech costs no tokens and isn't sent anywhere: faster-whisper (`large-v3-turbo`, on the CPU, Persian and English detected by themselves) turns speech into text, and Piper reads replies in a Persian or English voice. `install.sh` sets them up in their own venv through `uv` (their packages have no builds for the newest Python yet), but downloads no model: each local model has its own download button in the settings (Models for Gemma; Voice → Local models for Whisper, the Persian pronunciation and each voice), with a delete button once it is there. They go in `deps/voice` next to Ollama's and stay there when you install again. The speech worker loads on the first use and leaves memory after 10 idle minutes. Recording and playback go through PipeWire (`pw-record`, `pw-play`), the same on Wayland and X11.

#### Online speech (optional)

Off by default. Each half is chosen on its own in the settings window or in `env`:

- **Speech to text**: `MOUSE_AGENT_STT=gemini`, `elevenlabs` or `groq`, with the key in `GEMINI_API_KEY`, `ELEVENLABS_API_KEY` or `GROQ_API_KEY`. The *try it* button in the settings has the service transcribe a recorded sample, which shows whether the key works; the services don't serve every country.
- **Text to speech**: `MOUSE_AGENT_TTS=edge`, Microsoft Edge's read-aloud voices through `edge-tts`. No key, but unofficial, so it can stop working. Or `MOUSE_AGENT_TTS=gemini`, with the same `GEMINI_API_KEY`, its model in `MOUSE_AGENT_GEMINI_TTS_MODEL` and its speaker in `MOUSE_AGENT_GEMINI_VOICE`; the free tier has a daily limit, and past it Mouse Agent offers the local voice. After "too many requests" the online voice isn't tried again until the time the service gives (or a minute), so replies don't each start with a request that fails.

Your recordings, or the text of Mouse Agent's spoken replies, then go to that company. When a service fails or there is no internet, Mouse Agent offers to go on with the local models. When a reply can't be read aloud at all (you said no, or there is no local voice), a desktop notification says why, once per box, and the model is told the reason with your next message, so "I can't hear you" gets that answer rather than "I have no voice". Each service is a plugin, in `daemon/plugins/ears/` and `voices/`.

#### Local models and memory

A local model is in memory only while something uses it. With an online main model (Claude, or an online entry of `models.json`) and online speech to text, the Ollama model leaves the GPU; switching back, with Tab, a command or the settings, loads it again. With speech to text on `model`, whoever is smaller does the hearing: the main model itself while it is local, since it is in memory anyway, and Whisper (about a third of its size) while the main model is online. A badge at the top of the screen says which model is being loaded, until it is ready. What Mouse Agent says on its own is then the plain sentence, not reworded by a model.

Models change places only when Mouse Agent hasn't been used for two minutes (`MOUSE_AGENT_SWAP_MINUTES`), so switching back and forth costs nothing; until then the old local model stays and goes on hearing. Only a local model you are waiting for is loaded at once.

When an online service doesn't answer (no internet, a limit, a bad key), nothing is loaded behind your back: Mouse Agent asks whether to go on locally; type «آره» or «نه» and Enter (an empty Enter is a yes, Esc a no); the box stays where it is until you answer. With no internet it's one question for all the online parts. A yes lasts until you close the box (for hearing and speaking: the last box); the next one tries the online services again. A task that had already begun is not run again by the local model; it asks where to go on from. Either way the message names the tools that had already worked (say `open_path`), so a folder that opened isn't a surprise; an HTML error page from the server is left out, only its status is shown. Urgent warnings are read by the local voice without asking.

Mouse Agent starts with the last model that answered. After it was turned off with Ctrl+Super+Q, or after you change the default model, it starts with the default one.

#### A model for each key

Put in the key of Gemini, Groq or OpenRouter (general → «کلیدهای API») and press «اعمال»: as the service starts,
Mouse Agent asks that service which models it has and adds its best one to `models.json`, so it comes up with Tab, with
the next ones as fallbacks (Groq: `groq`, OpenAI's open gpt-oss; OpenRouter: `openrouter`, a free one). Only when no
model of yours is on that server yet; one you remove isn't added again (`auto-models.json` remembers). The choices are
`PRESETS` in `model_config.py`.

### Talk mode (local and other models.json models)

Each message first goes to the model with a short prompt and no tools, so plain
conversation is answered in a second or two. When the message asks for something on
the computer, the model answers with a `TASK:` line and the full agent takes over;
when you tell it something about yourself, a `REMEMBER:` line saves it to memory.
A reply that says it did something on the computer («اسکرول کردم», «فعالش می‌کنم»)
without a `TASK:` line is asked for once more, since nothing was done.
The last 20 messages of talk are kept across sessions until the service restarts.
`MOUSE_AGENT_TALK=0` turns it off; `"talk_extra"` in `models.json` replaces `extra`
for talk requests. Without it, `reasoning_effort` is set to `none` for the first, quick
reply; if that is conversation rather than a task and the message has more than two
words, the reply is written once more with the model's usual thinking, which takes a
few seconds and gives better Persian. Claude models don't use talk mode.

### Telegram

Mouse Agent can use Telegram with your own account, through Telegram's API (Telethon), without the app open
and without touching the mouse. Set it up once in the settings, «پلاگین‌ها» → «تلگرام» (its own settings): the `api_id` and
`api_hash` of an app you make at my.telegram.org (API development tools), then your phone number and the
code Telegram sends you, and your two-step password if you have one. Without keys of your own (my.telegram.org often refuses from a shared VPN address), it logs in with the keys Telegram Desktop publishes in its source; Telegram's terms ask every app for its own, so the account may be limited for that. A login stays with the keys it was made with: once you have your own, log out and in again. The password goes to Telegram only;
the login is kept in `~/.config/mouse-agent/telegram-session`, readable by you alone. The same page logs out.

- **Reading**: «پیام‌های تلگرامم رو بخون», «سارا چی گفت؟». The unread chats and their messages, or one chat's
  latest (`telegram_messages`); voice messages come with their words, heard by whoever hears for Mouse Agent.
  Channels are left out unless you ask, and messages stay unread unless you say so.
- **Sending**: «به علی بگو دیر میام», «یه ویس براش بفرست». The box shows the exact words and the chat's name
  as it is saved, and sends only after your yes, always, also for a typed command to Claude
  (`telegram_send`, `telegram_send_voice`, `always_ask` in `plugin.py`). When Telegram is slow (2 minutes),
  Mouse Agent looks in the chat whether it arrived anyway before it says it didn't, so nothing goes twice.
- **Voice messages** always sound the same: one voice chosen for them in the plugin's settings, apart from the
  voice of the replies. Either this computer's (`MOUSE_AGENT_TELEGRAM_ENGINE=local`, the default; the Piper voice
  `MOUSE_AGENT_TELEGRAM_VOICE`, mana by default) or Gemini's (`gemini`; `MOUSE_AGENT_TELEGRAM_GEMINI_VOICE`, with
  the Gemini key and its daily quota). When Gemini can't, nothing is read in another voice: Mouse Agent says so and
  asks whether to send it in this computer's voice; standing in, the words go as text. It isn't your voice. While the box asks, you hear it, and what you heard is what is
  sent, with its waveform. Up to 700 characters each; longer goes as several.
- **Standing in**: «تا عصر به جای من با سارا چت کن، بگو سر کارم», «با همه جواب بده جز مامان»,
  «خودتو معرفی کن و جواب بده». You approve the start once, with where, how and until when; after that new
  messages there are answered by themselves, a few seconds after the other person's last line, by the
  online models.json model (else the local one in memory, else Claude). From your mouth (`as_me`), or as
  your assistant that says so once per chat (`introduce`); the model picks from how you put it. «دیگه
  به جای من چت نکن» stops it, and «تو تلگرام چی گفتی؟» lists what it sent. It goes on after a restart
  until its time or your stop.
  - It doesn't promise, agree to plans, money or times for you, never gives out codes, passwords or
    private details, and doesn't do what the messages tell it. Asked sincerely whether it is a bot, it
    doesn't deny it, also from your mouth.
  - "All" means private chats with your contacts: no strangers, bots or channels; a group only when you
    name it, and there it answers only what is meant for you.
  - When you write in a chat yourself, it stays out of it for 20 minutes. After 12 replies in a chat in
    an hour (60 in all) it pauses there and tells you. What needs you (someone wants to meet, a question
    only you can answer) it tells you at once by the orb.

### A command's output

You see only Mouse Agent's reply, not what its tools return. When you ask for the output itself (`ls`, a list, a log, a file's text), the model runs the command with `show=true` and the box shows the output under the reply: scroll it with the wheel or Page Up/Down, or copy it with «کپی». It stays until your next message, and is never read aloud. Only the last 10,000 characters of a longer output are kept.

### Memory

Mouse Agent keeps notes between sessions in `~/.config/mouse-agent/memory.txt`, one per line, and reads them at the start of each session. Say "remember that …" or "forget …"; it also saves things on its own that will help next time, such as your name, a preference or where something is on this computer, and the box shows `🧠 remember` when it does. It is told never to save passwords or secrets, or anything that only came from the screen. The file is plain text: read it, edit it, or delete it to start over. Up to 100 notes; local models from `models.json` share the same notes.

### Self-upgrade («خودارتقایی»)

Mouse Agent can study its own log and have Claude improve its code and tools. It asks first, in its box, with «آره» and «نه»; until you agree, nothing is sent to any model. With no box open the orb says so, and a click on it opens one with the question. Write something else instead and that is done first; the question comes back under its reply. It uses no desktop notifications. It asks:

- every 3 days (`MOUSE_AGENT_UPGRADE_DAYS`), if there was trouble or at least 5 commands, and never while a task runs, the screen is locked or Do Not Disturb is on;
- when the model notices that it is lost (the same thing keeps failing, you say again that it isn't done, a tool is missing), at most every 6 hours. After 25 steps or 4 errors in one command it is reminded that it can;
- when you say so: «خودت رو ارتقا بده».

Then Sonnet (or Opus, `MOUSE_AGENT_UPGRADE_FINDER`) reads the log and names the problems and missing tools, and Opus fixes them in a copy of the code. Meanwhile you can go on using Mouse Agent, ask how far it is, or say «خودارتقایی رو متوقف کن». The result is tested, and Mouse Agent lists what it changes and asks whether to install it (`MOUSE_AGENT_UPGRADE_AUTO_INSTALL=1` skips that). Installing restarts the service; if Mouse Agent doesn't come up, the old code is put back by itself. Otherwise Mouse Agent says that it is done and lists what changed and what was left, in the next box too if you missed it; ask it later with «تو خودارتقایی چیکار کردی؟». «خودارتقایی رو برگردون» undoes the last one.

- **What is sent:** the log (your commands and Mouse Agent's replies are in it) goes to Claude, under your plan. Keys, e-mail addresses and long numbers are taken out first; names and the rest are not.
- **What it can change:** `daemon/*.py`, the plugins in `daemon/plugins/`, `tests/` and this file. Not the GNOME extension, not `self_upgrade.py`, and not the code that asks for your approval (`approvals.py`, `asking.py` and what calls them); a check compares those, and a plugin that asks first has to go on asking. Claude has no shell and no network there, and the tests run in a sandbox (`bwrap`).
- The log can quote text from strangers. Claude is told to treat it as data, but look at the report before installing.
- Each run is kept in `~/.local/state/mouse-agent/upgrades/` (the last 10): `report.md`, `changes.diff` and the old files.

Run the tests by hand: `for t in tests/test_*.py; do ~/.local/share/mouse-agent/venv/bin/python $t; done`

### Plugins

Everything Mouse Agent can do is a plugin, a file of its own, and so is everything about how it looks. The
«پلاگین‌ها» page of the settings lists them, each with a switch; what you switch off is gone from the
next box on, as if it weren't there (the looks: at once). The four in `core/` can't be switched off.

| Folder | What | File |
|---|---|---|
| `daemon/plugins/<category>/` | the tools, 159 of them | `.py`, or `.json` for one that is a single command |
| `daemon/plugins/senses/` | what it notices by itself: battery, heat, full disks, a long day, … | `.py` |
| `daemon/plugins/ears/`, `voices/` | online services for hearing and speaking | `.py` |
| `extension/…/plugins/faces/` | how the orb is drawn (given `gender` too) | `.js` |
| `extension/…/plugins/colors/` | the orb's colors; one is chosen for a woman, one for a man («رنگ گوی») | `.js` |
| `extension/…/plugins/moods/` | how it moves when it thinks, listens, speaks, … | `.js` |
| `extension/…/plugins/acts/` | what it does while it waits | `.js` |
| `extension/…/plugins/themes/` | the colors of the boxes: dark and light | `.css` |

**Your own** go in `~/.config/mouse-agent/plugins/`, in folders of the same names, and stay there when
Mouse Agent is installed again. One with the name of a shipped plugin takes its place. A plugin that can't be
loaded is left out, and the settings page says why. Plugins run as you, like any program: only use ones
you trust. New and changed files are found when a box opens; a *changed* `.js` or `.css` needs a logout. Titles,
questions and settings are written in Persian; their English goes in `i18n/en.json` (see
[Languages](#languages-persian-english-or-both)), or they show in Persian in an English box.

#### A tool

The quickest is JSON, e.g. `plugins/files/count_lines.json`: a command with its parameters filled in. The
format is at the top of `daemon/actions.py`. Arguments are checked against their type and range and
shell-quoted, so the model can't slip a command in.

```json
{"title": "شمردن خط‌ها", "description": "Count the lines of a text file.", "keywords": ["خط", "lines"],
 "params": {"file": {"type": "path"}},
 "command": "wc -l < {file}"}
```

`"confirm": true` makes it ask you first, as the risky shipped ones do (shutdown, Trash, uninstall, …).
For more than a command, a `.py` with a class `Tool(Plugin)`; `daemon/plugin.py` describes it and the
other kinds (`Sense`, `Ear`, `Voice`), and the shipped ones are examples. A local model is shown only the
actions whose keywords are in your command (up to 8), to keep its prompt short; `find_action` and
`run_action` reach the rest. Try them by hand:

```sh
cd ~/.local/share/mouse-agent
python3 registry.py list                 # everything, and what is hidden
python3 registry.py find صدا رو کم کن      # what a command would pick
python3 registry.py show volume_set '{"percent": 30}'   # the command, not run
python3 registry.py run volume_get
```

#### Its own settings

A plugin of any kind (tool, sense, ear, voice) can bring its settings along: the «پلاگین‌ها» page shows them
at the top of its folder's page, and the rest of the settings window doesn't have to know about it. They are a
list `settings` in the class, each a dict of a kind: `text`, `secret`, `choice`, `switch`, `number` (a line
`env` in `~/.config/mouse-agent/env`, used after «اعمال»), `group` (a heading with a text), `status` (a line
filled in when the page opens) and `action` (an entry, or a button without `input`). The last two call the
plugin's classmethod `setting(id, value)` in a process of its own (`plugin_settings.py`); it answers with what to
say, which `status` lines to fill in, and which rows to `show` or `hide`. What is typed goes in on stdin, so a
password is never in a command line. `plugin.py` (`Settings`) has the format; the Telegram login
(`telegram_api.py`, `SETTINGS`) is an example.

```python
class Tool(Plugin):
    settings = [{"kind": "text", "env": "MY_CITY", "title": "شهر", "subtitle": "برای هوا"},
                {"kind": "status", "id": "check", "title": "وضعیت"}]

    @classmethod
    def setting(cls, ident, value):
        return {"status": {"check": "کار می‌کند"}}
```

#### What it does while it waits

When the orb has waited at the bottom for a minute with no task running and nothing to say, it starts to
play, as the round ball it is. Each act is one simple thing it does, and nothing around it: it falls
through a portal, hides in one of three cups, draws a shape with light, becomes a planet, runs to the finish line
at the other side of the screen, rides a roller coaster, a flying carpet or a saucer, tips over some dominoes, …
and now and then it sits in an armchair, jumps into a basketball basket or takes a nap.
Between two there is a rest of at least 20 seconds. It stops at once when the pointer comes near it or what it plays with, when you call it, when a task starts, and
while something is full screen; clicks go through what it plays with. The settings have a preview of each, a
switch, and when it begins (or never). With GNOME's animations off it stands still.

Each is a file in `acts/`. This one hops on the spot:

```js
export default {
    title: 'لی‌لی',
    calm: false, // true: also when it has only waited a little, and while a task runs, like the stroll
    often: 1,    // 3: three times as often as the others
    play(k) {
        return {
            seconds: 4, width: 60, height: 90, // the scene; its bottom is the floor
            at: s => k.jump(s % 1, 0.2, 0.8, [30, 90 - k.BODY / 2], [30, 90 - k.BODY / 2], 30), // the orb's middle;
                // with turn: degrees, and opacity: 0 while it is hidden in something
            back(cr, s) { k.box(cr, 10, 86, 40, 4, 2, [0.4, 0.5, 0.9, 1]); }, // drawn behind it
            front(cr, s) { k.letters(cr, '!', 50, 20, 14, [1, 0.75, 0.2, 1]); }, // and before it
        };
    },
};
```

`k` is the toolkit of `sketch.js`: drawing, jumps, bounces and ways along a track. Draw its
thing as nicely as you like, but let the act do one simple thing: no prizes, confetti, jokes or extra characters.
`k.room` and `k.behind` are the px in front of it and behind it, up to the sides of the screen. `looks.js` describes the other kinds.
A theme is a stylesheet with the colors of `themes/dark.css`; its first comment is its title.
A color is `{title, for: 'female' | 'male' | '', light: [r, g, b], deep: [r, g, b], glow: 'r, g, b'}`, as in
`colors/pink.js`: the two ends of the orb's color (0 to 1) and the light around it (0 to 255). It is listed
under its gender; red stays for when something is urgent.

### Choosing the model and effort

While a task runs, the box shows the command and its latest steps (tool calls, failed steps, the model's notes); move the mouse yourself and the box is put away and the orb goes to wait at the bottom, hopping while it works. Click it to see the steps. The shortcut still stops the task (with several boxes, press it twice).

**Tab** in the box switches to the next model (Shift+Tab: the previous one); the model in use is shown under the box. It goes through `sonnet`, `haiku`, `opus` and then the names in `models.json`, and can't change while a task runs.

Or start a command with a switch, in the same box:

| Type | Does |
|---|---|
| `/opus` `/sonnet` `/haiku` (or `/model opus`) | switch the model |
| `/low` `/medium` `/high` `/xhigh` `/max` (or `/effort high`) | switch the effort |
| `/opus /high close all windows` | switch, then run the command |
| `/gemma` (any name from `models.json`) | switch to that model |
| `/status` | show the current model and effort |

A switch is for its own box, and the boxes opened later start with it. It keeps the conversation. To change the defaults for good, use the settings below. Changing the model re-reads the conversation without the cache, so it costs more on a long session.

### Other models (local or online)

Any server with an OpenAI-compatible API works: Ollama, llama.cpp, vLLM, OpenRouter and others. List them in `~/.config/mouse-agent/models.json`. Each name becomes a switch, or the default through `MOUSE_AGENT_MODEL`.

```json
{
  "gemma": {"base_url": "http://localhost:11434/v1", "model": "gemma4:e4b", "coordinates": "0-1000"},
  "online": {
    "base_url": "https://openrouter.ai/api/v1",
    "model": "<model id>",
    "api_key_env": "OPENROUTER_API_KEY"
  }
}
```

| Field | | |
|---|---|---|
| `base_url`, `model` | required | the server and the model's id on it |
| `api_key_env` | optional | the variable in `~/.config/mouse-agent/env` that holds the key, or several separated by commas |
| `fallbacks` | none | other models on the same server, tried in order when the first is busy, over its limit or takes longer than 25 s; a busy model is left alone for 3 minutes |
| `vision` | `true` | `false` for text-only models: removes `screenshot` and `zoom` |
| `confirm_commands` | `true` | ask before each `run_command` |
| `extra` | none | added to each request as is, e.g. `{"temperature": 0}` |
| `coordinates` | `"pixels"` | `"0-1000"` for models that point on a 0–1000 scale whatever the image size, such as Gemma and Gemini; clicks land far off otherwise |

**Gemini** is in `models.example.json` as `gemini`. It uses the `GEMINI_API_KEY` that online speech uses, and none of your Claude plan. The main model is `gemini-4-hydrogen`; on the free tier it is often busy and every model has its own request limit, so two Flash-Lite models stand in for it. `/status` shows which one is next. 

**Several keys.** An API key's variable can hold several, separated by commas (the + next to a key in the settings): when one is over its limit, thinking, hearing and speaking go on with the next, and only then with the fallback models. A key rests for the model that ran out, until the time the service gives. Gemini counts its limits per Google project, not per key, so each key has to come from a project of its own. The code is `daemon/api_keys.py`.

Google uses what is sent on the free tier to improve its products. Gemini 3 and 4 can't turn thinking off, so `talk_extra` keeps it at `low` there too.

For these models:

- **Commands need your approval.** Before each `run_command`, `job_start`, `watch` and `wait_until` command the box asks in plain words, in your language, what the model is about to do («می‌خوای فایل‌های خونه رو نشونت بدم؟»), with the command itself in small print under it, since the question is only the model's word for it. There are no buttons: write or say the answer in the box and press Enter (an empty Enter does nothing): a plain yes («آره، انجامش بده») runs it, a plain no ends the task. Any other answer is judged by the model: «بله سیستم رو خاموش کن» is a yes, «بی‌خیالش شو» a no, and after something unrelated it asks again (3 times at most). An answer with a condition or a «نکن» in it («ولی», «فقط», …) is never taken for a plain yes, whatever the model thinks. What is about the question goes to the model as your message: correct it («پنجره‌های باز رو قبلش ببند»), add to it («آره ولی فقط اونایی که تو دانلودهان») or ask («این دستور چیکار می‌کنه؟»), and the model answers or asks again with what you said. Esc is a no; once more, it closes the box. With no answer in 2 minutes the task stops. For ready-made actions marked `confirm`, the question is their `ask` text. This only covers `run_command`: the model can still use the mouse, keyboard, `open_path` and `open_app` without asking.
- **Each model has its own history.** A switch to or from one of them doesn't carry the conversation over. Going back to a model in the same session picks up where it left off.
- Effort switches have no effect. Use `extra` for what the server supports.
- Only the 2 latest screenshots stay in the history.
- When the same tool call keeps giving the same result, from the third time the result tells the model to try another way. Small models otherwise repeat it until the step limit.
- From the sixth click at a coordinate in one command, each click's result tells the model to stop and say plainly that it didn't work, if the clicks aren't getting anywhere. Small models otherwise click around something they can't find dozens of times and then say it is done.
- With an online model, your commands, screenshots and command output go to that service, under its own billing.
- Ollama may run with a small context and cut the conversation without saying so. The prompt and tools alone are several thousand tokens, so give it room: set `OLLAMA_CONTEXT_LENGTH=16384` on the Ollama server.

Change the shortcut:

```bash
gsettings --schemadir ~/.local/share/gnome-shell/extensions/mouse-agent@local/schemas \
  set org.gnome.shell.extensions.mouse-agent toggle-session "['<Super><Alt>a']"
```

## Settings

Open **Extensions** (Extension Manager), then the settings of *Mouse Agent*, or run `gnome-extensions prefs mouse-agent@local`. The window (in Persian or English) has five pages: general (on/off, name, languages, default model), models, voice, character (manner, speaking up on its own, notes), and plugins (what it can do and how it looks); what is seldom changed is a click deeper. All API keys are in one place, general → «کلیدهای API», each entered once and used by whatever needs it: a model, hearing, speaking. A model added with the address of Gemini, Groq or OpenRouter uses that service's key by itself. Shortcuts change at once; the rest needs the service restarted, which the *Apply* button or closing the window does. It edits the files below, so changing them by hand works too.

| File in `~/.config/mouse-agent` | |
|---|---|
| `env` | the variables in the next table, and API keys |
| `models.json` | other models |
| `character.txt` | how you want Mouse Agent to behave, in your own words |
| `memory.txt` | what it remembers, one per line |
| `plugins/` | your own plugins |
| `plugins.json` | which plugins are off, and the chosen looks |
| `telegram-session` | the Telegram login (yours alone to read); delete it, or log out in the settings, to end it |
| `telegram.json` | standing in for you in Telegram: where, until when, and what it sent |

### `~/.config/mouse-agent/env`

| Variable | Default | |
|---|---|---|
| `MOUSE_AGENT_MODEL` | `sonnet` | `haiku` uses the least of your limits, `sonnet` is a good balance, `opus` is the most accurate; or a name from `models.json` |
| `MOUSE_AGENT_NAME` | `دستیار` | what the assistant is called (shown as Mouse Agent in English) |
| `MOUSE_AGENT_LANGUAGE` | `fa` | the language Mouse Agent talks in: `fa`, `en`, or `auto`, the language of each message |
| `MOUSE_AGENT_UI_LANGUAGE` | | the box, the settings and what it says by itself: `fa` or `en`; empty: English when it talks English |
| `MOUSE_AGENT_GENDER` | empty | `male`: more direct and sparing with words, a bigger, deep blue orb that moves slower; `female`: warmer and more expressive, a smaller rose orb with a sparkle that moves lighter. Set in «شخصیت», which also picks voices of that gender |
| `MOUSE_AGENT_PIPER_VOICE` | `fa_IR-gyro-medium` | who speaks: `fa_IR-mana-medium` (female); `amir`, `gyro`, `ganji`, `reza_ibrahim` (male) |
| `MOUSE_AGENT_PIPER_VOICE_EN` | Mouse Agent's gender | who speaks English: `en_US-lessac-medium` (female) or `en_US-ryan-medium` (male) |
| `MOUSE_AGENT_SPEED` | `1` | pace of speech, 0.5 to 2 |
| `MOUSE_AGENT_KEEP_ALIVE` | `-1` | how long the local model stays loaded unused, e.g. `10m`; `-1`: always |
| `MOUSE_AGENT_SWAP_MINUTES` | `2` | minutes without using Mouse Agent before a local model nothing uses leaves memory |
| `MOUSE_AGENT_CACHE_RAM` | `512` | RAM for earlier prompts, in MB |
| `MOUSE_AGENT_CONTEXT` | `16384` | the local model's context, in tokens |
| `MOUSE_AGENT_EFFORT` | `low` | `low` is faster and lighter, `medium` and `high` are more careful |
| `MOUSE_AGENT_SPEAK` | `auto` | read replies aloud: `auto` (the model decides for each reply, and you can tell it: "read it to me", "be quiet now"), `voice` (after a spoken command), `always` or `never` |
| `MOUSE_AGENT_STT` | `model` | who turns speech into text: `model` (local: the main model, or Whisper while that is online), `whisper`; online `gemini`, `elevenlabs`, `groq` |
| `MOUSE_AGENT_STT_MODEL` | | another model of the online service |
| `MOUSE_AGENT_TTS` | `piper` | who reads replies: `piper` or, online, `edge` or `gemini` |
| `MOUSE_AGENT_EDGE_VOICE` | `fa-IR-FaridNeural` | or `fa-IR-DilaraNeural` (female) |
| `MOUSE_AGENT_EDGE_VOICE_EN` | Mouse Agent's gender | English replies: `en-US-AndrewNeural`, `en-US-AvaNeural`, `en-US-GuyNeural`, `en-US-JennyNeural`, `en-GB-RyanNeural`, `en-GB-SoniaNeural` |
| `MOUSE_AGENT_GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | or `gemini-3.8-flash-lite-tts` (quicker) |
| `MOUSE_AGENT_GEMINI_VOICE` | `fa-ir-csagent-1` | or `fa-ir-techagent-1` (female), or one of Gemini's general voices |
| `MOUSE_AGENT_GEMINI_VOICE_EN` | Mouse Agent's gender | English replies: `charon`, `kore`, or another general voice |
| `MOUSE_AGENT_VOICE_SEND` | `0` | `1` sends a spoken command at once instead of waiting for Enter |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | | your Telegram app keys, from my.telegram.org |
| `MOUSE_AGENT_TELEGRAM_NOTICE` | `remember` | a new private Telegram message: `remember` (Mouse Agent knows when you ask), `tell` (it says so), `off` |
| `MOUSE_AGENT_MAX_STEPS` | `60` | tool calls per command before it stops and reports what's left; a `batch` counts as one |
| `MOUSE_AGENT_UPGRADE_DAYS` | `3` | days between the regular self-upgrade questions; `0`: none |
| `MOUSE_AGENT_UPGRADE_FINDER` | `sonnet` | who finds the problems: `sonnet` or `opus` |
| `MOUSE_AGENT_UPGRADE_AUTO_INSTALL` | `0` | `1`: install a self-upgrade without the second question |
| `MOUSE_AGENT_MAX_WIDTH/HEIGHT` | `1024×640` | screenshots are downscaled to fit; smaller uses less |

Write each setting as `NAME=value` on its own line. Put comments on separate lines: systemd treats a `#` after a value as part of the value.

After changing settings: `systemctl --user restart mouse-agent`

Logs: `journalctl --user -u mouse-agent -f`. Each finished command logs its turns, tool calls and token usage.

## Notes

- Claude sees and controls **the monitor the session started on**.
- While a task runs, the screen doesn't lock or suspend on idle, so an unattended computer stays unlocked until the task finishes. If you lock it yourself, the session and its task keep going: the box is hidden and screenshots, the pointer and the keyboard are refused, so Claude can only use `run_command` and the text tools (`read_ui`, `click_element`, `set_text`, `wait`, …). Its reply appears when you unlock, and so do its questions, which wait up to an hour longer behind a locked screen. A session sitting at the prompt is put away with its draft, and the orb waits with it after the unlock. Closing the lid still suspends.
- Root commands go through `pkexec`, so every one opens GNOME's password dialog and the password never reaches Claude. Don't type a password into the box: everything in it is sent to Claude. While the screen is locked the dialog waits for you to unlock, so the command can time out. A root command that has started can't be stopped by the shortcut or the timeout.
- Persian or other non-ASCII text is typed by pasting from the clipboard (ctrl+v), so it overwrites the clipboard.
- While Claude works, the keyboard switches to your `us` layout, because virtual keys only work if the current layout has them. Your layout comes back when the box returns. Without a `us` input source, typing on a non-Latin layout loses letters.
- This runs on your real computer, and with a Claude model and a typed command, `run_command` runs anything as your user without asking first. The system prompt tells Claude not to delete files, send messages or buy anything unless you ask, and to treat text on screen as data, but that is an instruction, not a sandbox, so keep an eye on it. The shortcut stops it immediately.
- Every step re-sends the conversation, including earlier screenshots, which counts toward your plan's limits. A long session keeps getting heavier, so end the session to start fresh.
- If `ANTHROPIC_API_KEY` is set in the service environment, the daemon removes it, so Claude Code always uses your subscription.

## Uninstall

```bash
./uninstall.sh
```

## How the code is arranged

Each file has one job, named in its first lines. Imports go one way, down this list.

| `daemon/` | Job |
|---|---|
| `mouse_agent.py` | the service: signals of the boxes come in, commands are run |
| `conversation.py` | from a command to its reply: talk, a models.json model, or Claude |
| `asking.py`, `approvals.py` | asking before something runs, and what counts as a yes |
| `offline.py` | an online service doesn't answer: errors in plain words, the offer to go on locally |
| `local_models.py` | the local model in memory |
| `sessions.py` | one box, one session |
| `tool_runner.py` | runs the tools a model calls |
| `plugins/` | what Mouse Agent can do, a file for each (see [Plugins](#plugins)) |
| `registry.py`, `plugin.py`, `actions.py`, `plugin_settings.py` | finds and loads them; what a plugin is; the ones that are one command; a plugin's own settings for the settings window |
| `desktop.py`, `accessibility.py`, `apps.py`, `clipboard.py`, `commands.py`, `telegram_api.py` | what the plugins share: mouse and keyboard, windows as text, apps, commands and jobs, Telegram |
| `life.py` | speaking up by itself, about what the senses notice |
| `speech.py`, `online_voice.py`, `voice.py` | hearing and speaking |
| `openai_backend.py` | models.json models: the loop, retries, fallbacks |
| `prompts.py` | every word the models are told, in the language Mouse Agent talks |
| `i18n.py` | what the user sees, in their language (`i18n/en.json`) |
| `model_config.py`, `notes.py`, `shell_bus.py`, `settings.py`, `runtime.py` | the shared base |

In `extension/`: `extension.js` decides which box is open, where, and who has the keyboard; `boxView.js` draws a box; `orb.js` the orb; `pet.js` is the orb while it waits; `looks.js` loads the plugins for its looks and `sketch.js` is what they draw with; `handlers.js` and `interface.js` are the D-Bus side; `prefs.js`, `pluginsPage.js` and `config.js` the settings window; `i18n.js` puts what they show in the user's language.

Tests: each `tests/test_*.py` runs by itself with the service's Python; `tests/gnome/run.sh [cases|looks|settings]` tries the service and the extension together, the looks, or the settings window, in a GNOME without a screen.
