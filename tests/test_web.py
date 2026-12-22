"""The website end to end through Flask's test client."""
import hashlib
import json
import re
import struct
from html import unescape
from pathlib import Path

import pytest  # pyright: ignore[reportMissingImports]  # pylint: disable=import-error

from casetrainer import engine
from web import db as web_db
from web.db import connect, open_repo

PASSWORD = "correct horse battery"


def token(client, path="/login"):
    """Fetch a page and return the CSRF token of its form."""
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="_csrf" value="([^"]+)"', html).group(1)


def post(client, path, data=None, page=None, **kwargs):
    """POST a form with a valid CSRF token taken from ``page`` (default: the login page)."""
    data = dict(data or {})
    data["_csrf"] = token(client, page or "/login")
    return client.post(path, data=data, **kwargs)


def register(client, name="alice", password=PASSWORD):
    """Create an account through the form (and so log in), and read the welcome page: until then
    the quiz menu leads there (tests/test_welcome.py)."""
    answer = post(client, "/register", {"username": name, "password": password,
                                        "confirm": password}, page="/register")
    client.get("/welcome")
    return answer


@pytest.fixture(name="client")
def client_fixture(app):
    """A browser with an empty cookie jar."""
    return app.test_client()


def db_of(app):
    """A direct connection to the test database."""
    return connect(app.config["DATABASE"])


def repo_of(app):
    """The data objects on a direct connection to the test database."""
    return open_repo(db_of(app))


def current_answer(app, user_id):
    """What a perfect learner types now (read from the saved round, never from the page)."""
    cat = app.extensions["catalog"]
    state = repo_of(app).learning.load_round(user_id)["engine"]
    rnd = engine.Round.from_state(state, cat.load(state["quiz"]), cat.cfg)
    question = rnd.question
    source = question.get("_quiz", rnd.quiz)
    answer = question["answer"]
    if source.type_id in ("combine", "word_order"):
        parts = [answer.split("~~")[0].strip()]
    else:
        parts = [part.split("/")[0] for part in answer.split(",")]
    return rnd, parts


def answer_form(parts, action="check", step=0):
    """Form fields for the question page."""
    return {"action": action, "step": step, **{f"a{i}": value for i, value in enumerate(parts)}}


def step_of(app, user_id):
    """The step counter of the saved round."""
    return repo_of(app).learning.load_round(user_id)["step"]


# ---------- accounts ----------
def test_pages_need_login(client):
    """Visitors are sent to the login page."""
    for path in ("/quizzes", "/quiz", "/stats", "/account/"):
        response = client.get(path)
        assert response.status_code == 302 and "/login" in response.headers["Location"]


def test_register_login_logout(client):
    """The basic account life cycle."""
    assert register(client).status_code == 302
    assert client.get("/quizzes").status_code == 200
    post(client, "/logout", page="/quizzes")
    assert client.get("/quizzes").status_code == 302
    bad = post(client, "/login", {"username": "alice", "password": "nope-nope-nope"})
    assert b"Wrong username or password" in bad.data
    ok = post(client, "/login", {"username": "ALICE", "password": PASSWORD})  # names ignore case
    assert ok.status_code == 302 and client.get("/quizzes").status_code == 200


def test_password_is_hashed_and_rules_apply(app, client):
    """Only a salted hash is stored; short passwords and duplicates are refused."""
    register(client)
    row = db_of(app).execute("SELECT pw_hash FROM users").fetchone()
    assert PASSWORD not in row["pw_hash"] and row["pw_hash"].split(":")[0] in ("scrypt", "pbkdf2")
    other = app.test_client()
    assert b"at least 10" in register(other, "bob", "short").data
    assert b"taken" in register(other, "Alice").data
    assert b"3-30" in register(other, "a b").data


def test_invite_code_is_required_when_set(app):
    """With CT_INVITE_CODE the site is closed to people without the code."""
    app.config["INVITE_CODE"] = "sesame"
    client = app.test_client()
    refused = post(client, "/register", {"username": "bob", "password": PASSWORD,
                                         "confirm": PASSWORD, "invite": "wrong"}, page="/register")
    assert b"invite code" in refused.data
    ok = post(client, "/register", {"username": "bob", "password": PASSWORD,
                                    "confirm": PASSWORD, "invite": "sesame"}, page="/register")
    assert ok.status_code == 302


def test_registration_can_be_closed(app):
    """REGISTRATION=closed shuts the form."""
    app.config["REGISTRATION"] = "closed"
    assert app.test_client().get("/register").status_code == 403


def test_csrf_is_enforced(client):
    """A POST without the token is rejected, including for logged-in users."""
    assert client.post("/login", data={"username": "x", "password": "y"}).status_code == 400
    register(client)
    assert client.post("/logout").status_code == 400
    assert client.get("/quizzes").status_code == 200  # still logged in


def test_lockout_after_repeated_failures(client):
    """Five wrong passwords lock the name, even for the right password, for a while."""
    register(client)
    post(client, "/logout", page="/quizzes")
    for _ in range(5):
        post(client, "/login", {"username": "alice", "password": "wrong-wrong-wrong"})
    locked = post(client, "/login", {"username": "alice", "password": PASSWORD})
    assert locked.status_code == 429 and b"Too many" in locked.data


def test_login_redirect_stays_on_site(client):
    """The 'next' address must be local."""
    register(client)
    post(client, "/logout", page="/quizzes")
    for target in ("https://evil.example/", "//evil.example/"):
        response = post(client, "/login?next=" + target,
                        {"username": "alice", "password": PASSWORD})
        assert response.headers["Location"].startswith("/quizzes")
        post(client, "/logout", page="/quizzes")


def test_security_headers_and_cookie(client):
    """CSP, no sniffing, no framing; the session cookie is HttpOnly and SameSite."""
    response = client.get("/login")
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert "style=" not in response.get_data(as_text=True)  # CSP forbids inline styles


def test_password_change_logs_other_devices_out(app):
    """Changing the password ends every other session."""
    phone, laptop = app.test_client(), app.test_client()
    register(phone)
    post(laptop, "/login", {"username": "alice", "password": PASSWORD})
    new = "an entirely new passphrase"
    done = post(phone, "/account/password", {"current": PASSWORD, "new": new, "confirm": new},
                page="/account/")
    assert done.status_code == 302
    assert phone.get("/quizzes").status_code == 200
    assert laptop.get("/quizzes").status_code == 302


# ---------- quizzes ----------
def start(client, quiz_id, **fields):
    """Press 'Start' on a quiz."""
    return post(client, f"/start/{quiz_id}", fields, page="/quizzes")


def test_menu_lists_levels_and_all_quizzes(app, client):
    """Daily practice first, then A1, A2, B1; every quiz appears once."""
    register(client)
    html = client.get("/quizzes").get_data(as_text=True)
    order = [html.index(name) for name in ("Daily practice", "A1 - Beginner", "B1 - Intermediate")]
    assert order == sorted(order)
    for quiz in app.extensions["catalog"].quizzes:
        assert f"/start/{quiz.id}" in html


def test_menu_shows_where_you_stand(app, client):
    """In progress: a bar and how much was seen; completed: a check mark, at the end."""
    register(client)
    quiz = app.extensions["catalog"].load("102_a1_articles_accusative")
    items = [{"q": question["prompt"], "ok": True, "given": "", "a": "", "tags": {}}
             for question in quiz.questions]

    def tiles():
        html = client.get("/quizzes").get_data(as_text=True)
        part = html.split('data-key="a1/grammar-and-practice"')[1].split("</details>")[0]
        return part, re.findall(r"/start/(\w+)", part)

    learning = repo_of(app).learning
    run = {"quiz": quiz.id, "lang": "de", "ts": "2026-12-01T10:00:00"}
    learning.add_run(1, {**run, "score": 5, "total": 5, "items": items[:5]}, False)
    part, order = tiles()
    assert order[0] == quiz.id and f"5 of {len(items)} seen" in part and "completed" not in part
    learning.add_run(1, {**run, "score": len(items), "total": len(items), "items": items}, False)
    part, order = tiles()
    assert order[-1] == quiz.id and "✓ Completed" in part and "1 completed" in part


def test_open_and_closed_sections_follow_the_account(app, client):
    """Only what differs from the start is stored; unknown names are dropped."""
    register(client)

    def is_open(browser, key):
        html = browser.get("/quizzes").get_data(as_text=True)
        return re.search(rf'data-key="{key}"( open)?>', html).group(1) is not None

    assert is_open(client, "a1") and not is_open(client, "a1/vocabulary")
    names = re.findall(r'data-key="([^"]+)" open', client.get("/quizzes").get_data(as_text=True))
    names = [name for name in names if name != "b1"] + ["a1/vocabulary", "<script>"]
    assert post(client, "/quizzes/open", {"open": names}, page="/quizzes").status_code == 204
    stored = json.loads(repo_of(app).users.by_id(1)["menu_open"])
    assert stored == {"b1": 0, "a1/vocabulary": 1}
    other = app.test_client()
    post(other, "/login", {"username": "alice", "password": PASSWORD})
    assert is_open(other, "a1/vocabulary") and not is_open(other, "b1") and is_open(other, "a2")


def test_full_round_over_http(app, client):
    """Play a round with misses: retype, second chance, results, stats, stored history."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    assert start(client, "200_cases_mixed").status_code == 302
    assert client.get("/quiz").status_code == 200
    rounds = 0
    while True:
        rnd, parts = current_answer(app, uid)
        page = client.get("/quiz").get_data(as_text=True)
        answer = rnd.question["answer"]
        if len(answer) >= 6:
            assert answer not in page, "the page leaks the answer before it is answered"
        step = step_of(app, uid)
        miss = not rnd.second_chance and rounds % 3 == 0
        response = post(client, "/quiz", answer_form(["zzz"] * len(parts) if miss else parts,
                                                      step=step), page="/quiz")
        page = client.get("/quiz").get_data(as_text=True)
        if miss:
            assert answer.split("/")[0].split(",")[0] in page  # answer shown after a miss
            post(client, "/quiz", answer_form(["zzz"] * len(parts), step=step_of(app, uid)),
                 page="/quiz")
            assert b"Not quite" in client.get("/quiz").data
            step = step_of(app, uid)
            post(client, "/quiz", answer_form(parts, step=step), page="/quiz")
        step = step_of(app, uid)
        response = post(client, "/quiz", {"action": "next", "step": step}, page="/quiz")
        rounds += 1
        if "/results/" in response.headers.get("Location", ""):
            break
        assert rounds < 60
    result = client.get(response.headers["Location"])
    text = result.get_data(as_text=True)
    assert result.status_code == 200 and "Score:" in text and "KPIs" in text
    runs = db_of(app).execute("SELECT * FROM runs").fetchall()
    assert len(runs) == 1 and runs[0]["total"] == 12 and 0 < runs[0]["score"] < 12
    assert repo_of(app).learning.load_round(uid) is None
    assert client.get("/stats").status_code == 200
    assert "Weak spots" in client.get("/quizzes").get_data(as_text=True)


def test_stale_and_double_submits_are_ignored(app, client):
    """Re-sending an old form (back button, double click) must not skip or double-score."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "200_cases_mixed")
    _rnd, parts = current_answer(app, uid)
    form = answer_form(parts, step=step_of(app, uid))
    post(client, "/quiz", form, page="/quiz")
    post(client, "/quiz", form, page="/quiz")  # the same form again
    state = repo_of(app).learning.load_round(uid)["engine"]
    assert len(state["items"]) == 1


def test_i_dont_know_counts_as_wrong(app, client):
    """'I don't know' scores zero and asks for the answer to be typed in."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "200_cases_mixed")
    post(client, "/quiz", {"action": "skip", "step": step_of(app, uid)}, page="/quiz")
    state = repo_of(app).learning.load_round(uid)["engine"]
    assert state["items"][0]["ok"] is False and state["phase"] == engine.RETYPE


def test_case_quizzes_are_answered_with_buttons(app, client):
    """Identify-the-case shows four buttons; a tap is a check, and afterwards the right button
    is marked and a wrong pick too."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "210_identify_case")
    page = client.get("/quiz").get_data(as_text=True)
    assert page.count('name="choice"') == 4 and 'class="answer"' not in page
    assert "(nom / akk / dat / gen)" not in page  # the buttons replace the abbreviations
    rnd, _parts = current_answer(app, uid)
    right = rnd.question["answer"]
    wrong = next(name for name in ("Nominativ", "Akkusativ") if name != right)
    post(client, "/quiz", {"choice": wrong, "step": step_of(app, uid)}, page="/quiz")
    state = repo_of(app).learning.load_round(uid)["engine"]
    assert state["items"][0]["ok"] is False and state["phase"] == engine.RETYPE
    post(client, "/quiz", {"choice": right, "step": step_of(app, uid)}, page="/quiz")
    page = client.get("/quiz").get_data(as_text=True)
    assert re.search(rf'value="{right}" class="choice ok"', page)
    assert page.count("disabled data-key") == 4  # nothing more to tap until Next


def test_noun_gender_offers_der_die_das(app, client):
    """A content file can turn its one-blank questions into buttons (choices = der, die, das)."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "125_a1_noun_gender")
    page = client.get("/quiz").get_data(as_text=True)
    assert re.findall(r'name="choice" value="(\w+)"', page) == ["der", "die", "das"]
    assert "Pick the missing word" in page
    _rnd, parts = current_answer(app, uid)
    post(client, "/quiz", {"choice": parts[0], "step": step_of(app, uid)}, page="/quiz")
    state = repo_of(app).learning.load_round(uid)["engine"]
    assert state["items"][0]["ok"] is True and state["phase"] == engine.NEXT


def test_word_order_offers_pieces_to_tap(app, client):
    """Word order lists the shown pieces as buttons; the answer box stays for typing."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "115_a1_a2_word_order")
    page = client.get("/quiz").get_data(as_text=True)
    rnd, parts = current_answer(app, uid)
    pieces = re.findall(r'class="piece">([^<]+)<', page)
    assert sorted(pieces) == sorted(chunk.strip(".,;:!?") for chunk in rnd.question["chunks"])
    assert 'class="answer"' in page and "data-tap=" in page
    post(client, "/quiz", answer_form(parts, step=step_of(app, uid)), page="/quiz")
    assert 'class="piece"' not in client.get("/quiz").get_data(as_text=True)


def test_last_question_says_next_when_misses_come_back(app):
    """The last scored question leads to the second-chance questions, so it is not 'Finish'."""
    cat = app.extensions["catalog"]
    rnd = engine.Round.begin(cat.load("200_cases_mixed"), cat.cfg)
    for _ in range(rnd.main_len - 1):
        rnd.grade(["zzz"])
        rnd.skip_retype()
        rnd.advance()
    rnd.grade(["zzz"])
    rnd.skip_retype()
    assert rnd.next_label() == ("Next" if cat.cfg.second_chance else "Finish")


def test_listening_keeps_the_sentence_off_the_page(app, client):
    """A dictation page never contains the sentence; /quiz/say hands it to the play button."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    assert client.get("/quiz/say").status_code == 404  # no round
    start(client, "145_a1_listening")
    rnd, parts = current_answer(app, uid)
    sentence = rnd.question["answer"].split(" / ")[0]
    page = client.get("/quiz").get_data(as_text=True)
    assert sentence not in page and 'data-say="/quiz/say"' in page
    assert client.get("/quiz/say").get_json() == {"text": sentence}
    typed = sentence.lower().rstrip(".?!")  # punctuation and capitals are not checked
    post(client, "/quiz", answer_form([typed], step=step_of(app, uid)), page="/quiz")
    assert repo_of(app).learning.load_round(uid)["engine"]["items"][0]["ok"] is True
    assert parts  # (current_answer works for every quiz type)


def test_say_is_only_for_listening_questions(client):
    """Other quizzes have nothing to read aloud."""
    register(client)
    start(client, "200_cases_mixed")
    assert client.get("/quiz/say").status_code == 404


def test_matching_pairs_board_and_letters(app, client):
    """The pairs board lists the words and meanings; the letters in the boxes are checked."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "540_pairs_a1_basics")
    rnd, parts = current_answer(app, uid)
    page = client.get("/quiz").get_data(as_text=True)
    assert page.count('class="pw"') == len(rnd.question["words"]) == len(parts)
    assert page.count('class="pm"') == len(parts)
    post(client, "/quiz", answer_form(parts, step=step_of(app, uid)), page="/quiz")
    assert repo_of(app).learning.load_round(uid)["engine"]["items"][0]["ok"] is True


def test_reading_asks_about_whole_texts_with_buttons(app, client):
    """A reading round takes whole texts, questions in order; the options are buttons."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "150_a1_reading")
    rnd, _parts = current_answer(app, uid)
    texts = [rnd.quiz.questions[idx]["text"] for idx in rnd.order]
    runs = [key for idx, key in enumerate(texts) if idx == 0 or texts[idx - 1] != key]
    assert len(runs) == len(set(runs)) == 3  # three texts, each asked in one go
    page = client.get("/quiz").get_data(as_text=True)
    for option in rnd.question["options"]:
        assert f'value="{option}"' in page
    post(client, "/quiz", {"choice": rnd.question["answer"], "step": step_of(app, uid)},
         page="/quiz")
    assert repo_of(app).learning.load_round(uid)["engine"]["items"][0]["ok"] is True


def test_the_page_script_gets_only_the_quiz_card(app, client):
    """With X-Quiz-Card (sent by app.js) a check answers with the card alone, a stale form gets
    the current card, and the end of the round says where to go instead of redirecting."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "210_identify_case")
    live = {"X-Quiz-Card": "1"}
    form = {"choice": "Nominativ", "step": step_of(app, uid)}
    card = post(client, "/quiz", form, page="/quiz", headers=live).get_data(as_text=True)
    assert '<section class="quiz" data-title="' in card and "<html" not in card
    again = post(client, "/quiz", form, page="/quiz", headers=live)  # the same form again
    assert again.status_code == 200 and "<section class=\"quiz\"" in again.get_data(as_text=True)
    state = repo_of(app).learning.load_round(uid)["engine"]
    assert len(state["items"]) == 1  # the repeat was not scored
    reply = None
    for _ in range(200):  # 12 questions and their second chance, three steps each at most
        step = step_of(app, uid)
        rnd, _parts = current_answer(app, uid)
        if rnd.phase == engine.NEXT:
            reply = post(client, "/quiz", {"action": "next", "step": step}, page="/quiz",
                         headers=live)
            if reply.headers.get("X-Go"):
                break
        else:
            post(client, "/quiz", {"action": "skip", "step": step}, page="/quiz", headers=live)
    assert reply.status_code == 200 and reply.headers.get("X-Go", "").startswith("/results/")
    assert reply.get_data(as_text=True) == ""


def hint(client, given="", live=False, step=0):
    """Press the Hint button with something typed already."""
    return post(client, "/quiz", {"action": "hint", "step": step, "a0": given}, page="/quizzes",
                headers={"X-Quiz-Card": "1"} if live else {})


def test_hints_come_in_two_steps_and_count_as_correct(app, client):
    """The typed text stays, the answer is never on the page, the results say 'with a hint'."""
    register(client)
    post(client, "/start/200_cases_mixed", page="/quizzes")
    html = client.get("/quiz").get_data(as_text=True)
    assert 'value="hint"' in html and "Hint:</strong>" not in html
    first = hint(client, "abc").get_data(as_text=True)
    assert "Hint:</strong>" in first and 'value="abc"' in first and "More help" in first
    second = hint(client, "abc").get_data(as_text=True)
    assert "Hint 1:</strong>" in second and "Hint 2:</strong>" in second
    assert 'value="hint"' not in second  # nothing left to say
    assert "Hint 2:</strong>" in client.get("/quiz").get_data(as_text=True)  # kept with the round
    _rnd, parts = current_answer(app, 1)
    page = post(client, "/quiz", answer_form(parts), page="/quizzes").get_data(as_text=True)
    assert "Correct, with a hint" in page and "Hint 2:</strong>" not in page
    item = repo_of(app).learning.load_round(1)["engine"]["items"][0]
    assert item["ok"] and item["hint"] == 2


def test_the_page_script_gets_only_the_hints(app, client):
    """Nothing else of the card is replaced: typed text and tapped pieces stay as they are."""
    register(client)
    post(client, "/start/310_word_order", page="/quizzes")
    html = hint(client, live=True).get_data(as_text=True)
    assert html.count("<p>") == 1 and "<form" not in html and 'data-more="1"' in html
    html = hint(client, live=True).get_data(as_text=True)
    assert html.count("<p>") == 2 and 'data-more="0"' in html
    _rnd, parts = current_answer(app, 1)
    post(client, "/quiz", answer_form(parts), page="/quizzes")
    late = hint(client, live=True, step=0).get_data(as_text=True)  # sent before the answer
    assert "<form" in late and "with a hint" in late  # the card as it is now


def test_a_wrong_answer_is_explained(app, client):
    """The reason stands under the right answer; what was typed is escaped."""
    register(client)
    post(client, "/start/500_vocab_a1_basics", page="/quizzes")
    rnd, _parts = current_answer(app, 1)
    typed = rnd.question["answer"] + "x"
    page = post(client, "/quiz", answer_form([typed]), page="/quizzes").get_data(as_text=True)
    assert "Almost!" in page and 'class="why"' in page and "<strong>" in page
    post(client, "/quiz", {"action": "exit"}, page="/quizzes")
    post(client, "/start/115_a1_a2_word_order", page="/quizzes")
    _rnd, parts = current_answer(app, 1)
    page = post(client, "/quiz", answer_form([parts[0] + " <b>x</b>"]),
                page="/quizzes").get_data(as_text=True)
    assert "is too much" in page and "<b>x" not in page


def test_the_speaker_waits_for_the_answer(app, client):
    """The text to read aloud would give the answer away, so it comes with the feedback; read
    by itself only when that is switched on."""
    register(client)
    post(client, "/start/200_cases_mixed", page="/quizzes")
    html = client.get("/quiz").get_data(as_text=True)
    assert "data-text" not in html and "data-speaks" not in html
    rnd, parts = current_answer(app, 1)
    said = rnd.quiz.say(rnd.question)
    page = post(client, "/quiz", answer_form(["zzz"] * len(parts)), page="/quizzes")
    html = unescape(page.get_data(as_text=True))
    assert f'data-text="{said}"' in html and "data-auto" not in html
    post(client, "/account/speak", page="/account/")
    assert repo_of(app).users.by_id(1)["speak_auto"] == 1
    html = unescape(client.get("/quiz").get_data(as_text=True))
    assert "data-speaks" in html and f'data-auto="{said}"' in html
    post(client, "/quiz", {"action": "exit", "step": step_of(app, 1)}, page="/quizzes")
    post(client, "/start/150_a1_reading", page="/quizzes")
    html = client.get("/quiz").get_data(as_text=True)
    assert "Listen to the text" in html and "data-auto" not in html


def test_results_and_reference_can_be_heard(app, client):
    """Every stored answer has its sentence, also in a mix, where it comes from another quiz."""
    register(client)
    cat = app.extensions["catalog"]
    quiz = cat.load("200_cases_mixed")
    question = quiz.questions[0]
    item = {"q": question["prompt"], "ok": True, "given": "", "a": question["answer"]}
    run = {"lang": "de", "ts": "2026-12-01T10:00:00", "score": 2, "total": 2}
    for name, tags in ((quiz.id, {}), ("950_mix_daily", {"source": quiz.title})):
        run_id = repo_of(app).learning.add_run(
            1, {**run, "quiz": name, "items": [{**item, "tags": tags},
                                               {**item, "q": "gone", "tags": tags}]}, False)
        html = unescape(client.get(f"/results/{run_id}").get_data(as_text=True))
        assert html.count("data-text=") == 1 and f'data-text="{quiz.say(question)}"' in html
    html = client.get("/reference/0").get_data(as_text=True)
    assert "data-text=" in html and 'data-text="[' not in html
    assert "data-text=" in client.get("/guide/0").get_data(as_text=True)


def test_only_known_settings_can_be_switched(app, client):
    """The column name goes into the SQL text, so it has to be one of the list."""
    register(client)
    with pytest.raises(ValueError):
        repo_of(app).users.set_switch(1, "role", 1)


def test_the_passkey_button_stands_below_the_password(client):
    """Hidden until passkey.js finds a device that can do it."""
    html = client.get("/login").get_data(as_text=True)
    assert html.index(">Log in</button>") < html.index("Sign in with a passkey")
    assert "data-passkey-login hidden" in html and "Face ID, fingerprint or device PIN" in html


def test_exit_discards_the_round(app, client):
    """Leaving a round saves nothing."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "200_cases_mixed")
    post(client, "/quiz", {"action": "exit", "step": 0}, page="/quiz")
    assert repo_of(app).learning.load_round(uid) is None
    assert db_of(app).execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


def test_daily_mix_and_vocab_rounds_work(app, client):
    """Mixed rounds survive being saved between requests and credit their source quizzes."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    for quiz_id in ("950_mix_daily", "500_a1_vocab_starter"):
        if quiz_id not in app.extensions["catalog"].by_id:
            quiz_id = next(q.id for q in app.extensions["catalog"].quizzes if q.type_id == "vocab")
        assert start(client, quiz_id).status_code == 302
        for _ in range(60):
            _rnd, parts = current_answer(app, uid)
            step = step_of(app, uid)
            post(client, "/quiz", answer_form(parts, step=step), page="/quiz")
            response = post(client, "/quiz", {"action": "next", "step": step + 1}, page="/quiz")
            if "/results/" in response.headers.get("Location", ""):
                break
        else:
            pytest.fail("round never ended")
    count = db_of(app).execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    derived = db_of(app).execute("SELECT COUNT(*) FROM runs WHERE derived = 1").fetchone()[0]
    assert derived == 1 and count > 2  # the mix copy plus the per-quiz runs plus the vocab run


def test_the_mix_setting_and_results_of_the_old_mix(app, client):
    """The switch in the settings turns vocabulary on; results of the old second mix keep a name."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    page = client.get("/account/").get_data(as_text=True)
    assert 'id="set-mix" role="switch" aria-checked="false"' in page
    post(client, "/account/mix", page="/account/")
    page = client.get("/account/").get_data(as_text=True)
    assert 'id="set-mix" role="switch" aria-checked="true"' in page
    assert repo_of(app).users.by_id(uid)["mix_vocab"] == 1
    start(client, "950_mix_daily")
    assert "vocab" in {quiz.type_id for quiz in app.extensions["catalog"].quizzes}
    assert "955_mix_with_vocab" not in client.get("/quizzes").get_data(as_text=True)
    run = {"quiz": "955_mix_with_vocab", "lang": "de", "ts": "2026-12-20T10:00:00", "score": 1,
           "total": 1, "items": [{"q": "x", "ok": True, "given": "x", "a": "x", "tags": {}}]}
    run_id = repo_of(app).learning.add_run(uid, run, True)
    assert client.get(f"/results/{run_id}").status_code == 200
    stats = client.get("/stats").get_data(as_text=True)
    assert "Daily mix" in stats and "955_mix" not in stats


def test_users_are_isolated(app):
    """Nobody can open or influence another user's results."""
    alice, bob = app.test_client(), app.test_client()
    register(alice)
    register(bob, "bob")
    uid = db_of(app).execute("SELECT id FROM users WHERE username = 'alice'").fetchone()["id"]
    start(alice, "200_cases_mixed")
    for _ in range(40):
        _rnd, parts = current_answer(app, uid)
        step = step_of(app, uid)
        post(alice, "/quiz", answer_form(parts, step=step), page="/quiz")
        response = post(alice, "/quiz", {"action": "next", "step": step + 1}, page="/quiz")
        if "/results/" in response.headers.get("Location", ""):
            break
    run_url = response.headers["Location"]
    assert alice.get(run_url).status_code == 200
    assert bob.get(run_url).status_code == 404
    assert b"Nothing to show yet" in bob.get("/stats").data
    assert bob.get("/quiz").status_code == 302  # bob has no round of his own


def test_unknown_quiz_is_404(client):
    """Quiz ids are looked up in the catalog, never used as file names."""
    register(client)
    assert start(client, "..%2F..%2Fcfg").status_code == 404
    assert start(client, "does_not_exist").status_code == 404


# ---------- account data ----------
def test_export_and_delete(app, client):
    """Export contains the history; deleting removes the user and every row."""
    register(client)
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    start(client, "200_cases_mixed")
    for _ in range(40):
        _rnd, parts = current_answer(app, uid)
        step = step_of(app, uid)
        post(client, "/quiz", answer_form(parts, step=step), page="/quiz")
        response = post(client, "/quiz", {"action": "next", "step": step + 1}, page="/quiz")
        if "/results/" in response.headers.get("Location", ""):
            break
    data = json.loads(client.get("/account/export").data)
    assert data["username"] == "alice" and len(data["runs"]) == 1
    wrong = post(client, "/account/delete", {"current": "not my password"}, page="/account/")
    users = db_of(app).execute("SELECT COUNT(*) FROM users").fetchone()[0]
    assert wrong.status_code == 302 and users == 1
    post(client, "/account/delete", {"current": PASSWORD}, page="/account/")
    conn = db_of(app)
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0
    assert client.get("/quizzes").status_code == 302


def test_theme_toggle(app, client):
    """Dark mode is remembered per user."""
    register(client)
    post(client, "/account/theme", page="/quizzes")
    assert 'data-theme="dark"' in client.get("/quizzes").get_data(as_text=True)
    assert db_of(app).execute("SELECT theme FROM users").fetchone()["theme"] == "dark"


def setting(client, name, value):
    """Press one of the choices or switches on the Accessibility page."""
    return post(client, "/access/", {"name": name, "value": value}, page="/access/")


def html_tag(client, path="/login"):
    """The opening <html ...> tag of a page: it carries the look."""
    return client.get(path).get_data(as_text=True).split("<html")[1].split(">")[0]


@pytest.mark.parametrize("look", ["redgreen", "blueyellow", "contrast"])
def test_colour_choices(client, look):
    """A colour choice is shown on <html>, before and after login, and defined in palette.css."""
    assert "data-cb" not in html_tag(client)
    setting(client, "colours", look)
    assert f'data-cb="{look}"' in html_tag(client)
    register(client)
    assert f'data-cb="{look}"' in html_tag(client, "/quizzes")
    css = client.get("/palette.css").get_data(as_text=True)
    mine = f':root[data-cb="{look}"]'
    for selector in (mine, f'{mine}[data-theme="dark"]', f"{mine}:not([data-theme])"):
        assert f"{selector} {{" in css
    assert css.count("{") == css.count("}")
    setting(client, "colours", "standard")
    assert "data-cb" not in html_tag(client, "/quizzes")


def test_the_old_colorblind_switch_is_carried_over(app, client):
    """Whoever had the earlier switch on keeps those colours, and can then change them."""
    register(client)
    conn = db_of(app)
    conn.execute("UPDATE users SET colorblind = 1, access = ''")
    conn.commit()
    assert 'data-cb="redgreen"' in html_tag(app_login(app), "/quizzes")
    other = app_login(app)
    setting(other, "colours", "standard")
    assert "data-cb" not in html_tag(app_login(app), "/quizzes")


def app_login(app, name="alice"):
    """A new browser (no cookies) logged in to an account that exists."""
    client = app.test_client()
    post(client, "/login", {"username": name, "password": PASSWORD})
    return client


def test_accessibility_settings_follow_the_account(app, client):
    """Chosen on one device, there on the next; another account is not affected."""
    setting(client, "size", "large")  # before the account exists
    register(client)
    setting(client, "targets", "1")
    tablet = app_login(app)
    assert "a11y-large" in html_tag(tablet, "/quizzes")
    assert "a11y-targets" in html_tag(tablet, "/quizzes")
    setting(tablet, "size", "largest")
    assert "a11y-largest" in html_tag(client, "/quizzes")
    other = app.test_client()
    register(other, "bob")
    assert "a11y-" not in html_tag(other, "/quizzes")
    assert setting(client, "size", "huge").status_code == 400
    assert setting(client, "secret", "1").status_code == 400


def test_settings_pages_have_no_password_box(client):
    """Password boxes are on pages of their own, so nothing offers to fill them in on the tabs."""
    register(client)
    for path in ("/account/", "/access/", "/account/data"):
        html = client.get(path).get_data(as_text=True)
        assert 'type="password"' not in html and 'type="email"' not in html
        assert "autofocus" not in html
        for tab in ("/account/", "/account/security", "/access/", "/account/data"):
            assert f'href="{tab}"' in html
    security = client.get("/account/security").get_data(as_text=True)
    assert security.count('type="password"') == 1  # inside the closed Face ID form
    assert 'data-passkey-add hidden' in security
    for path in ("/account/email", "/account/password", "/account/delete"):
        html = client.get(path).get_data(as_text=True)
        assert 'autocomplete="current-password"' in html and "autofocus" not in html


def test_check_answers_with_the_page_and_two_database_statements(app, client, monkeypatch):
    """Check returns the feedback page itself and touches the database twice (read, then write)."""
    register(client)
    quiz_id = re.search(r'action="/start/([^"]+)"', client.get("/quizzes").get_data(as_text=True))
    post(client, f"/start/{quiz_id.group(1)}", page="/quizzes")
    uid = db_of(app).execute("SELECT id FROM users").fetchone()["id"]
    _, parts = current_answer(app, uid)
    seen = []

    class Spy:  # pylint: disable=too-few-public-methods
        """A connection that records the kind of each statement."""
        def __init__(self, conn):
            self.conn = conn

        def execute(self, sql, *args):
            """Record, then run."""
            seen.append(sql.split()[0])
            return self.conn.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(self.conn, name)

    real = web_db.open_backend
    monkeypatch.setattr(web_db, "open_backend", lambda config: Spy(real(config)))
    form = answer_form(parts, step=step_of(app, uid))
    form["_csrf"] = token(client, "/quiz")
    seen.clear()
    response = client.post("/quiz", data=form)
    assert response.status_code == 200 and b"headline" in response.data
    assert seen == ["SELECT", "INSERT"]  # the user with the round, then the new state
    assert step_of(app, uid) == form["step"] + 1


def test_start_address_goes_to_the_quizzes(client):
    """/ leads to the quizzes, which ask for login; the picture start page is the separate
    home page of the main domain (home/), not part of this site."""
    assert client.get("/").headers["Location"] == "/quizzes"
    assert client.get("/quizzes").headers["Location"].startswith("/login")
    assert client.get("/static/index.png").status_code == 404


def test_static_and_palette_addresses_carry_a_content_hash(client):
    """Pages link to /static/x?v=<hash>, which may be cached for a year; unhashed stays fresh."""
    html = client.get("/login").get_data(as_text=True)
    links = re.findall(r'(?:href|src)="(/static/[^"]+|/palette\.css[^"]*)"', html)
    assert links and all(re.search(r"\?v=[0-9a-f]{10}$", link) for link in links), links
    versioned = client.get(next(link for link in links if "style.css" in link))
    assert "immutable" in versioned.headers["Cache-Control"] and versioned.status_code == 200
    palette = client.get(next(link for link in links if "palette" in link))
    assert "immutable" in palette.headers["Cache-Control"] and b":root" in palette.data
    assert client.get("/palette.css").headers["Cache-Control"] == "no-store"
    # the address changes with the content
    from web import looks  # pylint: disable=import-outside-toplevel
    digest = hashlib.sha256(looks.palette_text().encode()).hexdigest()[:10]
    assert digest in next(link for link in links if "palette" in link)


@pytest.fixture(name="guarded")
def guarded_fixture(app, monkeypatch):
    """The site with Turnstile switched on; Cloudflare's answer is decided by ``verdict``."""
    from web import turnstile  # pylint: disable=import-outside-toplevel
    app.config.update(TURNSTILE_SITE="site-key", TURNSTILE_SECRET="secret")
    verdict = {"success": True}
    asked = []

    def fake(secret, answer, address, key=None):
        asked.append((secret, answer, address))
        verdict.setdefault("keys", []).append(key)
        if isinstance(verdict.get("raise"), Exception):
            raise verdict["raise"]
        return verdict

    monkeypatch.setattr(turnstile, "_ask_cloudflare", fake)
    return verdict, asked


def test_turnstile_is_off_unless_both_keys_are_set(client):
    """No keys, no widget, no extra rules in the content security policy."""
    page = client.get("/login")
    assert b"cf-turnstile" not in page.data
    assert "challenges.cloudflare.com" not in page.headers["Content-Security-Policy"]


def test_turnstile_widget_and_policy_on_the_three_forms(client, guarded):
    """Login, register and forgot-password show the widget and allow Cloudflare's script."""
    assert guarded
    for path in ("/login", "/register"):
        page = client.get(path)
        assert b'class="cf-turnstile" data-sitekey="site-key"' in page.data, path
        assert "script-src 'self' https://challenges.cloudflare.com" in \
            page.headers["Content-Security-Policy"]
        assert "frame-src https://challenges.cloudflare.com" in \
            page.headers["Content-Security-Policy"]
    assert b"cf-turnstile" not in client.get("/quizzes").data  # not on other pages


def test_login_and_registration_need_a_genuine_answer(app, client, guarded):
    """A missing, refused or unverifiable answer stops the form before it is looked at."""
    verdict, asked = guarded
    form = {"username": "alice", "password": PASSWORD, "confirm": PASSWORD}
    assert post(client, "/register", form, page="/register").status_code == 200
    assert db_of(app).execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0
    assert not asked  # without an answer nothing is even sent to Cloudflare
    verdict["success"] = False
    assert post(client, "/register", {**form, "cf-turnstile-response": "tok"},
                page="/register").status_code == 200
    assert db_of(app).execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0
    verdict["success"] = True
    verdict["raise"] = OSError("down")  # Cloudflare unreachable: refuse
    assert post(client, "/register", {**form, "cf-turnstile-response": "tok"},
                page="/register").status_code == 200
    assert db_of(app).execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0
    del verdict["raise"]
    post(client, "/register", {**form, "cf-turnstile-response": "tok"}, page="/register")
    assert db_of(app).execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 1
    assert asked[-1] == ("secret", "tok", "127.0.0.1")


def test_an_unreachable_check_is_tried_again_with_the_same_key(client, guarded):
    """A lost connection is retried once with the same idempotency key (so Cloudflare does not
    refuse the answer as used twice); the visitor is told it was a connection problem."""
    verdict, asked = guarded
    verdict["raise"] = OSError("cold start")
    form = {"username": "carol", "password": PASSWORD, "confirm": PASSWORD,
            "cf-turnstile-response": "tok"}
    page = post(client, "/register", form, page="/register").get_data(as_text=True)
    assert len(asked) == 2
    assert verdict["keys"][0] is not None
    assert verdict["keys"][0] == verdict["keys"][1]
    assert "connection problem" in page
    del verdict["raise"]
    verdict["success"] = False
    page = post(client, "/register", form, page="/register").get_data(as_text=True)
    assert "did not go through" in page


def test_login_is_refused_without_an_answer_and_counts_no_failure(client, guarded):
    """A bot that skips the check gets a 400 and does not use up the user's lockout allowance."""
    verdict, _ = guarded
    register_with = {"username": "bob", "password": PASSWORD, "confirm": PASSWORD,
                     "cf-turnstile-response": "tok"}
    post(client, "/register", register_with, page="/register")
    post(client, "/logout", page="/account/")
    for _ in range(8):
        assert post(client, "/login", {"username": "bob", "password": PASSWORD}).status_code == 400
    assert verdict["success"]
    ok = post(client, "/login", {"username": "bob", "password": PASSWORD,
                                 "cf-turnstile-response": "tok"})
    assert ok.status_code == 302 and "/quizzes" in ok.headers["Location"]


def test_static_files_and_palette_do_not_touch_the_database(client, monkeypatch):
    """Every page loads them, so a logged-in visitor must not cost a user lookup each time."""
    register(client)
    asked = []
    real = web_db.open_backend

    class Spy:  # pylint: disable=too-few-public-methods
        """A connection that records statements."""
        def __init__(self, conn):
            self.conn = conn

        def execute(self, sql, *args):
            """Record, then run."""
            asked.append(sql)
            return self.conn.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(self.conn, name)

    monkeypatch.setattr(web_db, "open_backend", lambda config: Spy(real(config)))
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/palette.css").status_code == 200
    assert not asked
    assert client.get("/quizzes").status_code == 200 and asked  # pages still look the user up


def test_every_page_reports_its_server_time(client):
    """Server-Timing (browser developer tools) shows how long the site took for a request."""
    timing = client.get("/login").headers["Server-Timing"]
    assert timing.startswith("app;dur=")


def test_server_time_says_where_the_container_runs(client, monkeypatch):
    """Cloudflare's location variables are added, with nothing that could break the header."""
    monkeypatch.setenv("CLOUDFLARE_LOCATION", 'ord01";x')
    monkeypatch.setenv("CLOUDFLARE_REGION", "ENAM")
    timing = client.get("/login").headers["Server-Timing"]
    assert 'desc="container in ord01x, ENAM"' in timing


def test_an_error_is_never_cached_for_a_year(client):
    """A missing versioned file answers 404 without the one-year header."""
    response = client.get("/static/nope.css?v=abcdef1234")
    assert response.status_code == 404
    assert "immutable" not in response.headers.get("Cache-Control", "")


def test_the_site_is_installable(client):
    """A manifest with icons that exist, and the tags iPhone and Android look for."""
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["Content-Type"].startswith("application/manifest+json")
    data = manifest.get_json()
    assert data["display"] == "standalone" and data["start_url"] == "/quizzes"
    assert {icon["sizes"] for icon in data["icons"]} == {"192x192", "512x512"}
    for icon in data["icons"]:
        assert client.get(icon["src"]).status_code == 200, icon["src"]
    html = client.get("/login").get_data(as_text=True)
    for needle in ('rel="manifest"', 'rel="apple-touch-icon"', "apple-mobile-web-app-capable",
                   "mobile-web-app-capable", "viewport-fit=cover"):
        assert needle in html, needle
    touch = re.search(r'rel="apple-touch-icon" href="([^"]+)"', html).group(1)
    assert client.get(touch).status_code == 200


def test_icons_are_square_png_of_the_stated_sizes():
    """The generated icons match what the manifest promises (tools/make_icons.py)."""
    folder = Path(__file__).resolve().parent.parent / "web" / "static" / "icons"
    for name, size in (("icon-192.png", 192), ("icon-512.png", 512),
                       ("apple-touch-icon.png", 180)):
        header = (folder / name).read_bytes()[:24]
        assert header[:8] == b"\x89PNG\r\n\x1a\n", name
        assert struct.unpack(">II", header[16:24]) == (size, size), name


def test_sign_in_and_security_sections_live_on_their_own_page(app):
    """Password, Face ID and two-factor login sit on the Security tab, not the Account tab."""
    client = app.test_client()
    register(client)
    account = client.get("/account/").get_data(as_text=True)
    assert "Change password" not in account and "Passkey" not in account
    security = client.get("/account/security").get_data(as_text=True)
    assert "Change password" in security and "Passkey</strong>" in security
    assert "Two-factor login" in security


def test_accessibility_settings_work_before_login(app):
    """The settings are saved in a cookie, so a visitor can set them without an account."""
    client = app.test_client()
    assert "a11y-large" not in client.get("/login").get_data(as_text=True)
    setting(client, "reading", "1")
    saved = setting(client, "size", "large")
    assert saved.status_code == 302 and "ct_access=" in saved.headers["Set-Cookie"]
    login = client.get("/login").get_data(as_text=True)
    assert "a11y-large" in login and "a11y-reading" in login and "a11y-targets" not in login
    client.set_cookie("ct_access", "size=huge,focus=2")  # unknown values fall back to defaults
    assert "a11y-large" not in client.get("/login").get_data(as_text=True)
    assert "a11y-focus" not in client.get("/login").get_data(as_text=True)
    post(client, "/access/", {"reset": "1"}, page="/access/")
    assert 'class=""' in html_tag(client)
