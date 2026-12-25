from plugin import Plugin


class Tool(Plugin):
    title = "گشتن میان ابزارهای آماده"
    description = (
        "Search the ready-made system actions (settings, audio, display, network, power, system info, files, "
        "packages, ...) by words in any language. Returns matching action names with their arguments; run one "
        "with run_action.")
    schema = {"type": "object", "required": ["query"], "properties": {"query": {"type": "string"}}}
    core = True

    def status(self, args):
        return f"🔎 {args.get('query', '')[:60]}"

    def run(self, args):
        catalog = self.ctx.plugins.actions
        names = catalog.find(str(args.get("query", "")))
        if not names:
            return "No action matches. Use run_command instead."
        return "\n".join(catalog[name].signature() for name in names)
