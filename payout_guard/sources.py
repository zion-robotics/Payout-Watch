class SourceBook:
    """Collects the data behind every number, so the brief can cite it as [1], [2]..."""

    def __init__(self):
        self.items = []

    def add(self, label, url=None):
        entry = (label, url)
        if entry not in self.items:
            self.items.append(entry)
        return self.items.index(entry) + 1

    def render(self, only=None, mapping=None):
        lines = []
        for i, (label, url) in enumerate(self.items, 1):
            if only is not None and i not in only:
                continue
            n = mapping.get(i, i) if mapping else i
            lines.append(f"[{n}] {label}" + (f" - {url}" if url else ""))
        return "\n".join(lines)
