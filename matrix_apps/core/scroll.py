class ScrollState:
    """Tracks the horizontal scroll offset of a text label that is wider than its viewport."""

    def __init__(self, text_width, viewport_width, speed_px_per_frame=1):
        self.text_width = text_width
        self.viewport_width = viewport_width
        self.speed_px_per_frame = speed_px_per_frame
        self.offset = viewport_width

    def needs_scroll(self):
        return self.text_width > self.viewport_width

    def advance(self):
        if not self.needs_scroll():
            return
        self.offset -= self.speed_px_per_frame
        if self.offset < -self.text_width:
            self.offset = self.viewport_width
