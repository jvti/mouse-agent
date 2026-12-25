"""Run by tool_runner.run_batch, which gives each of its actions to execute."""

from plugin import Plugin
from settings import MAX_BATCH


class Tool(Plugin):
    title = "چند کار پشت سر هم"
    description = (
        "Run several tools in order in one step. Each action is a tool name plus that tool's arguments, e.g. "
        "[{\"tool\": \"click_text\", \"text\": \"Save\"}, {\"tool\": \"type\", \"text\": \"report\"}, {\"tool\": \"key\", \"text\": "
        "\"Return\"}, {\"tool\": \"read_screen\"}]. Stops at the first error. Only the last image (screenshot or zoom) "
        "comes back.")
    schema = {
        "type": "object",
        "required": ["actions"],
        "properties": {
            "actions": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_BATCH,
                "items": {"type": "object", "required": ["tool"], "properties": {"tool": {"type": "string"}}},
            },
        },
    }
    core = True
    did = "چند کار پشت سر هم"
