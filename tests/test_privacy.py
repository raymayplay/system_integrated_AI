import subprocess

from ray import tools
from ray.claude_code import CodingWorkspace
from ray.privacy import check_before_publish, personal_identifiers

from test_claude_code import tools as fake_cli  # noqa: F401  (fixture with fake gh/claude)

FAKE_KEY = "sk-ant-" + "api03-" + "x" * 40


def git_repo(path):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    return path


def test_identifiers_from_notes():
    ids = personal_identifiers("My email is alex.k@example.com\nmy phone is +91 98765 43210\nI like jazz")
    assert "alex.k@example.com" in ids and "919876543210" in ids


def test_private_files_are_ignored_not_published(tmp_path):
    repo = git_repo(tmp_path / "app")
    (repo / "app.py").write_text("print('hi')")
    (repo / ".env").write_text("API_KEY=123")
    (repo / ".ray-claude.log").write_text("my prompts")
    assert check_before_publish(repo) == []
    assert ".env" in (repo / ".gitignore").read_text()
    listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=repo, capture_output=True, text=True).stdout
    assert ".env" not in listed and ".ray-claude.log" not in listed and "app.py" in listed


def test_secrets_and_personal_data_block_publishing(tmp_path):
    repo = git_repo(tmp_path / "app")
    (repo / "config.js").write_text(f"const key = '{FAKE_KEY}';")
    (repo / "about.html").write_text("Contact: alex.k@example.com or 98765 43210")
    notes = tmp_path / "notes.txt"
    notes.write_text("my email is alex.k@example.com, phone 9876543210")
    problems = check_before_publish(repo, notes)
    assert "config.js contains an Anthropic API key" in problems
    assert any(p.startswith("about.html contains your personal") for p in problems)


def test_publish_refuses_when_secrets_found(fake_cli):
    ws = CodingWorkspace()
    ws.project = fake_cli / "RayProjects" / "leaky"
    ws.project.mkdir(parents=True)
    (ws.project / "main.py").write_text(f"KEY = '{FAKE_KEY}'")
    result = ws.publish()
    assert result.startswith("I didn't publish, to protect your privacy: main.py contains an Anthropic API key")
    assert not (fake_cli / "gh.log").exists() or "create" not in (fake_cli / "gh.log").read_text()
