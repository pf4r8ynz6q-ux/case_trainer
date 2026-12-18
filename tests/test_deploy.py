"""The Cloudflare files (wrangler.jsonc, worker/index.js, Dockerfile) agree with each other."""
import json
import re

from casetrainer import core

ROOT = core.BASE
SECRETS = {"CT_SECRET_KEY", "CT_D1_API_TOKEN", "CT_SMTP_PASSWORD", "CT_INVITE_CODE",
           "CT_TURNSTILE_SECRET"}


def wrangler():
    """wrangler.jsonc as a dict (whole-line // comments removed)."""
    lines = (ROOT / "wrangler.jsonc").read_text("utf-8").splitlines()
    return json.loads("\n".join(line for line in lines if not line.strip().startswith("//")))


def worker_source():
    """The Worker's JavaScript."""
    return (ROOT / "worker" / "index.js").read_text("utf-8")


def forwarded_names():
    """The settings the Worker copies into the container."""
    block = re.search(r"const FORWARDED = \[(.*?)\];", worker_source(), re.S).group(1)
    return set(re.findall(r'"(CT_[A-Z0-9_]+)"', block))


def test_class_and_binding_names_match():
    """The container class, the Durable Object binding and the migration name one class."""
    config, source = wrangler(), worker_source()
    name = config["containers"][0]["class_name"]
    binding = config["durable_objects"]["bindings"][0]
    assert binding["class_name"] == name and name in config["migrations"][0]["new_sqlite_classes"]
    assert f"export class {name} extends Container" in source
    assert f"env.{binding['name']}" in source
    assert config["main"] == "worker/index.js" and (ROOT / config["main"]).exists()
    assert (ROOT / config["containers"][0]["image"]).name == "Dockerfile"


def test_port_matches_the_dockerfile():
    """The Worker forwards to the port gunicorn listens on."""
    port = re.search(r"defaultPort = (\d+)", worker_source()).group(1)
    assert f"0.0.0.0:{port}" in (ROOT / "Dockerfile").read_text("utf-8")


def test_secrets_stay_out_of_the_config_and_all_settings_are_forwarded():
    """No secret value sits in wrangler.jsonc, and the Worker forwards every variable in it."""
    variables = set(wrangler()["vars"])
    assert not variables & SECRETS
    assert variables <= forwarded_names() and SECRETS <= forwarded_names()


def test_every_forwarded_setting_is_read_by_the_site():
    """A setting the Worker forwards but the site never reads would be a typo."""
    code = "".join(path.read_text("utf-8") for path in (ROOT / "web").glob("*.py"))
    for name in forwarded_names():
        assert name in code, name


def test_git_and_docker_ignore_the_node_files():
    """node_modules and local Worker state are neither committed nor copied into the image."""
    assert "node_modules/" in (ROOT / ".gitignore").read_text("utf-8")
    ignored = (ROOT / ".dockerignore").read_text("utf-8").split()
    assert "node_modules" in ignored and "web" not in ignored and "casetrainer" not in ignored


def test_assets_are_the_flask_static_folder_and_the_worker_uses_the_binding():
    """The Worker serves web/static/ (the container's own copy stays as a fallback)."""
    assets = wrangler()["assets"]
    assert (ROOT / assets["directory"]).resolve() == (ROOT / "web" / "static").resolve()
    assert f"env.{assets['binding']}" in (ROOT / "worker" / "static.js").read_text("utf-8")
    assert assets.get("run_worker_first") is True  # else /static/ never reaches the Worker's code


def test_cleanup_cron_observability_and_backup_script():
    """The daily cleanup is scheduled and wired up, logs are sampled, backups stay out of git."""
    config, source = wrangler(), worker_source()
    assert config["triggers"]["crons"] and "async scheduled(" in source and "cleanUp(" in source
    assert config["observability"]["enabled"] and config["observability"]["head_sampling_rate"] < 1
    assert any(entry["binding"] == "DB" for entry in config["d1_databases"])
    assert "backups/" in (ROOT / ".gitignore").read_text("utf-8").split()
    script = (ROOT / "scripts" / "backup_d1.bat").read_text("utf-8")
    assert "d1 export" in script and "--remote" in script
