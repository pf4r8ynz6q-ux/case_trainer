"""The settings pages: look, accessibility, and what stands on which tab."""
import pytest  # pylint: disable=import-error

from test_web import PASSWORD, db_of, post, register


def setting(client, name, value):
    """Press one of the choices or switches on the Accessibility page."""
    return post(client, "/access/", {"name": name, "value": value}, page="/access/")


def html_tag(client, path="/login"):
    """The opening <html ...> tag of a page: it carries the look."""
    return client.get(path).get_data(as_text=True).split("<html")[1].split(">")[0]


def app_login(app, name="alice"):
    """A new browser (no cookies) logged in to an account that exists."""
    client = app.test_client()
    post(client, "/login", {"username": name, "password": PASSWORD})
    return client


def test_theme_toggle(app, client):
    """Dark mode is remembered per user."""
    register(client)
    post(client, "/account/theme", page="/quizzes")
    assert 'data-theme="dark"' in client.get("/quizzes").get_data(as_text=True)
    assert db_of(app).execute("SELECT theme FROM users").fetchone()["theme"] == "dark"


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


def test_sign_in_and_security_sections_live_on_their_own_page(app):
    """Password, Face ID and two-factor login sit on the Security tab, not the Account tab."""
    client = app.test_client()
    register(client)
    account = client.get("/account/").get_data(as_text=True)
    assert "Change password" not in account and "Passkey" not in account
    security = client.get("/account/security").get_data(as_text=True)
    assert "Change password" in security and "Passkey</strong>" in security
    assert "Two-factor login" in security
