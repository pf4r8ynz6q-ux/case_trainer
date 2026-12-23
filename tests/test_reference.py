"""Reference tables, grammar guide, and the links from quiz questions."""
import re

import pytest  # pylint: disable=import-error

from casetrainer import core, refdata
from web import reference
from web.catalog import Catalog
from test_web import register, post, start  # pylint: disable=wrong-import-order


@pytest.fixture(name="client")
def client_fixture(app):
    """A logged-in browser."""
    client = app.test_client()
    register(client)
    return client


def test_reference_needs_login(app):
    """Reference and guide are for logged-in users like the rest of the site."""
    client = app.test_client()
    for path in ("/reference", "/reference/0", "/guide", "/guide/0"):
        assert client.get(path).status_code == 302


def test_every_tab_renders_with_examples(app, client):
    """All tables render; every row has a hidden-able examples row with sentences."""
    ref = app.extensions["reference"]
    assert len(ref.tables) == 8
    for idx, table in enumerate(ref.tables):
        html = client.get(f"/reference/{idx}").get_data(as_text=True)
        assert table["title"] in html
        assert html.count('class="datarow') == len(table["rows"])
        assert html.count('class="ex-item') == len(table["rows"])  # one examples list per row
        assert "<mark>" in html  # example words are highlighted
    quick = client.get(f"/reference/{len(ref.tables)}")
    assert quick.status_code == 200 and b"Quick rules" in quick.data
    assert client.get(f"/reference/{len(ref.tab_titles)}").status_code == 404


def test_case_colours_and_bands(app, client):
    """Case rows get case classes, other rows cycle through the bands."""
    articles = client.get("/reference/0").get_data(as_text=True)
    assert "case-Nominativ" in articles and "case-Genitiv" in articles
    tables = app.extensions["reference"].tables
    plain = [idx for idx, table in enumerate(tables)
             if sum(refdata.case_tag(row[0]) == "plain" for row in table["rows"]) >= 2]
    assert plain, "no table has rows without case colours"
    html = client.get(f"/reference/{plain[0]}").get_data(as_text=True)
    assert "band0" in html and "band1" in html


def test_row_parameter_focuses_the_right_row(app, client):
    """?row=zum opens the zum row of the Contractions tab, like the desktop button."""
    ref = app.extensions["reference"]
    idx = ref.tab_titles.index("Contractions")
    html = client.get(f"/reference/{idx}?row=zum").get_data(as_text=True)
    focused = re.search(r'<tr class="datarow[^"]*selected[^"]*"[^>]*>(.*?)</tr>', html, re.S)
    assert focused and "zum" in focused.group(1)
    assert " selected" not in client.get(f"/reference/{idx}").get_data(as_text=True)


def test_guide_topics_and_topic_search(app, client):
    """34 topics; ?topic= jumps to the first title with that start."""
    ref = app.extensions["reference"]
    assert len(ref.topics) == 40
    for idx, topic in enumerate(ref.topics):
        response = client.get(f"/guide/{idx}")
        assert response.status_code == 200 and topic["title"].split(" (")[0] in response.get_data(
            as_text=True).replace("&amp;", "&")
    jump = client.get("/guide?topic=Perfekt")
    target = ref.topics[int(jump.headers["Location"].rsplit("/", 1)[1])]["title"]
    assert target.lower().startswith("perfekt")
    assert client.get("/guide?topic=zzz").headers["Location"].endswith("/guide/0")
    assert client.get("/guide/999").status_code == 404


def test_text_above_an_example_stays_above_it():
    """Without an empty line between them, too."""
    text = """# One
        First this.
        > Das [ist] ein Satz. :: That is a sentence.
        Then this.
        - point
        | a | b |
        ! tip"""
    topics = refdata.parse_guide(text)
    assert [kind for kind, _data in topics[0]["blocks"]] == ["p", "ex", "p", "bullet", "table",
                                                             "note"]


def test_guide_tables_and_lists(client):
    """Tables become real tables, bullets lists, tips boxes."""
    html = client.get("/guide/0").get_data(as_text=True)
    assert "<table" in html and "<th>Case</th>" in html and 'class="tip"' in html
    assert "<ul>" in html and "<strong>" in html and "<mark>" in html


def test_markup_is_escaped():
    """Guide text is data, never HTML."""
    assert str(reference.bold_html("a <script>x</script> **b**")) == \
        "a &lt;script&gt;x&lt;/script&gt; <strong>b</strong>"
    assert str(reference.marked_html("Ich [sehe] <b>")) == "Ich <mark>sehe</mark> &lt;b&gt;"


def test_palette_css_matches_the_desktop_palettes(client):
    """The site's colours come from casetrainer/palettes.py, in light and dark."""
    css = client.get("/palette.css")
    text = css.get_data(as_text=True)
    assert css.mimetype == "text/css"
    assert "--case-Akkusativ: #fde7e4;" in text  # light
    assert '[data-theme="dark"]' in text and "--case-Akkusativ: #6b3037;" in text


def test_every_quiz_question_links_to_an_existing_page(app):
    """'See in reference' never points nowhere, and rows named by the desktop exist here."""
    cat = app.extensions["catalog"]
    ref = app.extensions["reference"]
    linked = 0
    for quiz in cat.quizzes:
        for question in quiz.questions:
            target = refdata.reference_target(quiz, question)
            if target is None:
                continue
            title, row = target
            with app.test_request_context():
                url = reference.link_for(quiz, question)
            assert url, (quiz.id, target)
            linked += 1
            if title in ref.tab_titles and row:
                table = ref.tables[ref.tab_titles.index(title)]
                assert reference.focus_index(table, row) is not None, (quiz.id, target)
    assert linked > 500


def test_question_page_offers_the_link_only_after_answering(client):
    """No hint of the answer before checking; the link appears with the feedback."""
    start(client, "200_cases_mixed")
    assert b"See in reference" not in client.get("/quiz").data
    post(client, "/quiz", {"action": "skip", "step": 0}, page="/quiz")
    html = client.get("/quiz").get_data(as_text=True)
    assert "See in reference" in html and 'href="/reference/' in html


def test_missing_content_gives_empty_pages():
    """A language folder without cases.ini or guide.txt must not break start-up."""
    from casetrainer import core  # pylint: disable=import-outside-toplevel
    cfg = core.Config()
    cfg.lang = "xx"
    (core.BASE / cfg.content_dir / "xx").mkdir(exist_ok=True)
    try:
        ref = reference.ReferenceData(cfg)
        assert not ref.tables and not ref.topics and not ref.tab_titles
    finally:
        (core.BASE / cfg.content_dir / "xx").rmdir()
    assert Catalog  # imported for the fixture module


def test_reference_pages_use_the_wide_frame(client):
    """Reference and guide get the wide layout, quiz pages stay narrow."""
    def frame(path):
        """The class of the page's main element."""
        return re.search(r'<main id="main" tabindex="-1" class="([^"]*)">',
                         client.get(path).get_data(as_text=True)).group(1)
    assert frame("/reference/0") == frame("/guide/0") == "wide"
    assert frame("/quizzes") == ""


def test_fragment_mode_returns_only_the_body(client):
    """?fragment=1 is what the quiz page loads into its side panel."""
    for url in ("/reference/0?fragment=1", "/guide/0?fragment=1"):
        html = client.get(url).get_data(as_text=True)
        assert "<html" not in html and "<header" not in html and "refpage" in html
    jump = client.get("/guide?topic=Perfekt&fragment=1")
    assert "fragment=1" in jump.headers["Location"]
    assert "<html" in client.get("/reference/0").get_data(as_text=True)


def test_reference_opens_beside_the_question_not_in_a_new_tab(client):
    """The link stays in the same tab (and is progressively enhanced into a side panel)."""
    start(client, "200_cases_mixed")
    before = client.get("/quiz").get_data(as_text=True)
    assert 'id="ref-panel"' in before and "hidden" in before  # panel exists, closed
    post(client, "/quiz", {"action": "skip", "step": 0}, page="/quiz")
    html = client.get("/quiz").get_data(as_text=True)
    link = re.search(r'<a class="button ref-link"([^>]*)>', html)
    assert link and "target=" not in link.group(1)
    url = re.search(r'href="([^"]+)"', link.group(1)).group(1)
    assert client.get(url).status_code == 200  # works as a plain page without JavaScript


def test_tab_colours_come_from_the_palette(client):
    """Tab buttons use the desktop's tab colours."""
    css = client.get("/palette.css").get_data(as_text=True)
    assert "--tab-on: #2f6fb0;" in css and "--tab-off: #e6e6e6;" in css and "--box:" in css


def test_cases_have_their_german_names_in_every_text():
    """Nominativ, Akkusativ, Dativ, Genitiv: no text switches to the English names."""
    english = re.compile(r"\b(nominative|accusative|dative|genitive)\b", re.I)
    for path in sorted((core.BASE / "content" / "de").glob("*.*")):
        found = english.search(path.read_text("utf-8"))
        assert not found, f"{path.name}: {found.group()}"
