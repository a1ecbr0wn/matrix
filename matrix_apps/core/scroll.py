class ScrollState:
    """Tracks the horizontal scroll offset of a text label that is wider than its viewport.

    exit_margin: extra distance (in the same local coordinate space) the text must
    travel past -text_width before wrapping — useful when the caller's coordinate
    space is offset within a larger display, so clearing the local viewport is not
    the same as clearing the whole screen.
    """

    def __init__(self, text_width, viewport_width, speed_px_per_frame=1, exit_margin=0):
        self.text_width = text_width
        self.viewport_width = viewport_width
        self.speed_px_per_frame = speed_px_per_frame
        self.exit_margin = exit_margin
        self.offset = viewport_width

    def needs_scroll(self):
        return self.text_width > self.viewport_width

    def advance(self):
        if not self.needs_scroll():
            return
        self.offset -= self.speed_px_per_frame
        if self.offset < -(self.text_width + self.exit_margin):
            self.offset = self.viewport_width
