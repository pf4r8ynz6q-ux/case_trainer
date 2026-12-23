"""The templates: names of the page frame must not hide what a page is given."""
import ast
from pathlib import Path

from jinja2 import nodes

WEB = Path(__file__).resolve().parent.parent / "web"


def frame_names(app, template="base.html"):
    """Macros, imports and variables at the top level of a template. The pages that extend it see
    them, and they win over a value of the same name given to ``render_template``."""
    source = app.jinja_env.loader.get_source(app.jinja_env, template)[0]
    names = set()
    for node in app.jinja_env.parse(source).body:
        if isinstance(node, nodes.Macro):
            names.add(node.name)
        elif isinstance(node, nodes.Assign):
            names |= {name.name for name in node.find_all(nodes.Name) if name.ctx == "store"}
        elif isinstance(node, nodes.FromImport):
            names |= {name if isinstance(name, str) else name[1] for name in node.names}
        elif isinstance(node, nodes.Import):
            names.add(node.target)
    return names


def given_names():
    """(file, line, name) of every value the site gives to a template."""
    for path in sorted(WEB.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "render_template":
                yield from ((path.name, node.lineno, word.arg) for word in node.keywords)


def test_no_page_loses_a_value_to_the_frame(app):
    """The link to the authenticator app was once hidden by a macro called 'link'."""
    frame, given = frame_names(app), list(given_names())
    assert {"nav_item", "icon", "dark"} <= frame and len(given) > 30
    assert not [found for found in given if found[2] in frame]
