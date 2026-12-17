"""A tiny line chart drawn on a Tk canvas (no extra packages)."""
import tkinter as tk

LEFT, RIGHT, TOP, BOTTOM = 52, 18, 16, 38
GRID = (0, 25, 50, 75, 100)


def layout(points, width, height):
    """Pixel position (x, y) of every (label, percent) point inside the plot area."""
    plot_w = width - LEFT - RIGHT
    plot_h = height - TOP - BOTTOM
    count = len(points)
    coords = []
    for idx, (_label, value) in enumerate(points):
        x_pos = LEFT + (plot_w * idx / (count - 1) if count > 1 else plot_w / 2)
        coords.append((x_pos, TOP + plot_h * (100 - value) / 100))
    return coords


class LineChart:
    """Percent (0-100) over time; first, last and a few labels in between are shown."""

    def __init__(self, parent, pal, height=260):
        """Create the canvas; call ``plot`` to give it data."""
        self.pal = pal
        self.points = []
        self.canvas = tk.Canvas(parent, height=height, bg=pal["card"], highlightthickness=1,
                                highlightbackground=pal["edge"])
        self.canvas.bind("<Configure>", lambda _event: self.draw())

    def plot(self, points):
        """Show a list of (label, percent) points."""
        self.points = list(points)
        self.draw()

    def draw(self):
        """Redraw grid, line and labels for the current canvas size."""
        canvas, pal = self.canvas, self.pal
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 120 or height < 80:
            return
        for value in GRID:
            y_pos = TOP + (height - TOP - BOTTOM) * (100 - value) / 100
            canvas.create_line(LEFT, y_pos, width - RIGHT, y_pos, fill=pal["edge"], dash=(2, 4))
            canvas.create_text(LEFT - 8, y_pos, text=f"{value}%", anchor="e", fill=pal["muted"])
        coords = layout(self.points, width, height)
        if len(coords) > 1:
            canvas.create_line(*[num for pair in coords for num in pair], fill=pal["tab_on"],
                               width=2)
        for x_pos, y_pos in coords:
            canvas.create_oval(x_pos - 4, y_pos - 4, x_pos + 4, y_pos + 4, fill=pal["tab_on"],
                               outline=pal["card"])
        step = max(1, len(coords) // 6)
        for idx in sorted(set(range(0, len(coords), step)) | {len(coords) - 1}):
            canvas.create_text(coords[idx][0], height - BOTTOM + 16, text=self.points[idx][0],
                               fill=pal["muted"])
