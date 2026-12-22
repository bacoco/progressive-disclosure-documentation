import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from pdd import decisions
from pdd.decisions import DecisionError, execute

AUTHOR = {"kind": "ai", "name": "agent-fictif"}
SECRETS = {
    "aws": "AKIA" + "ABCDEFGHIJKLMNOP",
    "github": "ghp_" + "a1B2" * 10,
    "assignment": "password=" + "correcthorse",
    "dollar": "password=" + "$uperSecret",
    "colon": "api_key: " + "abc123def456",
    "url": "postgres://user:" + "pa55word@db.example/x",
    "private_key": "-----BEGIN " + "PRIVATE KEY-----",
    "service": "sk-" + "demo-v1-" + "a1B2c3D4e5F6g7H8i9J0k",
    "gitlab": "glpat-" + "a1B2" * 5,
    "npm": "npm_" + "a1B2" * 9,
    "bearer": "Authorization: Bearer " + "abcdef0123456789abcdef",
}


def decision(identifier="limite-essais", **changes):
    return {
        "id": identifier, "author": AUTHOR, "state": "accepted",
        "title": "Limiter les essais", "problem": "Une coupure brève fait échouer l'envoi.",
        "constraints": ["Aucun doublon"],
        "options": [
            {"title": "Trois essais", "chosen": True, "reason": "Latence bornée"},
            {"title": "Cinq essais", "chosen": False, "reason": "Latence excessive"},
        ],
        "before": "Un seul essai.", "after_expected": "Trois essais au plus.",
        "consequences": "Envoi plus lent en cas de panne.",
        "sources": ["src/envoi.py"], "tests": ["tests/test_envoi.py"],
        "evidence": [{"command": "pytest", "result": "passed", "summary": "Essais fictifs"}],
        **changes,
    }


def git(root, *args):
    return subprocess.run(
        ["git", "-C", root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
        check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "projet"
    for name, text in {"src/envoi.py": "ESSAIS = 1\n", "tests/test_envoi.py": "assert True\n",
                       ".gitignore": "prive/\n"}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    git(root.parent, "init", "-q", root)
    git(root, "add", ".")
    git(root, "commit", "-qm", "Base")
    return root


def refused(repo, operation, arguments):
    with pytest.raises(DecisionError) as error:
        execute(repo, operation, arguments)
    return error.value.payload()["error"]


def files(repo):
    folder = repo / "docs/decisions"
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def revise(repo, version, **changes):
    return execute(repo, "revise", {"id": "limite-essais", "author": AUTHOR, "expected_version": version,
                                    "reason": "Nouveau constat", "changes": changes})


def test_a_recorded_decision_keeps_its_context_base_commit_and_premises(repo):
    result = execute(repo, "record", decision())
    assert result["version"] == 1 and result["freshness"] == "valide"
    assert result["path"] == "docs/decisions/limite-essais/0001.json"
    stored = json.loads((repo / result["path"]).read_text(encoding="utf-8"))
    assert stored["base_commit"] == git(repo, "rev-parse", "HEAD")
    assert stored["author"] == AUTHOR
    assert [option["reason"] for option in stored["content"]["options"]] == ["Latence bornée", "Latence excessive"]
    assert "freshness" not in json.dumps(stored)
    view = execute(repo, "get", {"id": "limite-essais"})
    assert view["revisions"] == [stored]
    assert [(p["path"], p["state"]) for p in view["premises"]] == [
        ("src/envoi.py", "unchanged"), ("tests/test_envoi.py", "unchanged")]


def test_revision_preserves_earlier_files_and_requires_the_current_version(repo):
    execute(repo, "record", decision())
    first = files(repo)
    assert revise(repo, 1, title="Limiter à trois essais")["version"] == 2
    assert files(repo)["limite-essais/0001.json"] == first["limite-essais/0001.json"]
    before = files(repo)
    error = refused(repo, "revise", {"id": "limite-essais", "author": AUTHOR, "expected_version": 1,
                                     "reason": "Trop tard", "changes": {"title": "Écrasement"}})
    assert (error["code"], error["details"]) == ("version_conflict", {"expected": 1, "current": 2})
    ahead = {"id": "limite-essais", "author": AUTHOR, "expected_version": 7, "reason": "Trop tôt",
             "changes": {"title": "Trou"}}
    assert refused(repo, "revise", ahead)["details"] == {"expected": 7, "current": 2}
    assert refused(repo, "record", decision())["code"] == "already_exists"
    assert files(repo) == before
    contents = [r["content"] for r in execute(repo, "get", {"id": "limite-essais"})["revisions"]]
    assert [c["title"] for c in contents] == ["Limiter les essais", "Limiter à trois essais"]
    assert contents[0]["options"] == contents[1]["options"]


@pytest.mark.parametrize("operation", ["record", "revise"])
def test_only_one_concurrent_writer_wins(repo, operation, monkeypatch):
    if operation == "revise":
        execute(repo, "record", decision())
    writers = 8
    barrier = threading.Barrier(writers)
    publish = decisions.publish

    def together(*args):
        barrier.wait(timeout=10)
        return publish(*args)

    monkeypatch.setattr(decisions, "publish", together)

    def write(number):
        try:
            if operation == "record":
                execute(repo, "record", decision(title=f"Auteur {number}"))
            else:
                revise(repo, 1, title=f"Auteur {number}")
            return number
        except DecisionError as error:
            return error.code

    with ThreadPoolExecutor(writers) as pool:
        results = list(pool.map(write, range(writers)))
    winners = [r for r in results if isinstance(r, int)]
    assert len(winners) == 1
    assert {r for r in results if r not in winners} == {
        "already_exists" if operation == "record" else "version_conflict"}
    view = execute(repo, "get", {"id": "limite-essais"})
    assert view["revisions"][-1]["content"]["title"] == f"Auteur {winners[0]}"
    assert view["version"] == len(files(repo)) == (1 if operation == "record" else 2)


def test_changed_or_missing_premise_requires_review_until_it_is_examined_again(repo):
    execute(repo, "record", decision())

    def freshness():
        return execute(repo, "get", {"id": "limite-essais"})["freshness"]

    (repo / "src/envoi.py").write_text("ESSAIS = 3\n")
    assert freshness() == "à réexaminer"
    assert revise(repo, 1, title="Titre seul")["freshness"] == "à réexaminer"
    result = revise(repo, 2, sources=["src/envoi.py"])
    assert result["freshness"] == "à réexaminer"
    assert execute(repo, "get", {"id": "limite-essais"})["stale_evidence"] == [0]
    evidence = [{"command": "pytest", "result": "passed", "summary": "Relancé"}]
    assert revise(repo, 3, evidence=evidence)["freshness"] == "valide"
    (repo / "tests/test_envoi.py").unlink()
    assert freshness() == "à réexaminer"


def test_decision_without_source_is_unknown_and_replaced_decision_says_so(repo):
    execute(repo, "record", decision("sans-source", sources=[], tests=[], evidence=[]))
    execute(repo, "record", decision("ancienne"))
    execute(repo, "record", decision("brouillon", state="proposed", supersedes=["ancienne"]))
    states = {d["id"]: d["freshness"] for d in execute(repo, "list", {})["decisions"]}
    assert states == {"sans-source": "inconnue", "ancienne": "valide", "brouillon": "valide"}
    execute(repo, "record", decision("nouvelle", supersedes=["ancienne"]))
    view = execute(repo, "get", {"id": "ancienne"})
    assert (view["freshness"], view["superseded_by"]) == ("remplacée", ["nouvelle"])
    assert refused(repo, "record", decision("seule", supersedes=["absente"]))["code"] == "not_found"
    error = refused(repo, "revise", {"id": "ancienne", "author": AUTHOR, "expected_version": 1,
                                     "reason": "Boucle", "changes": {"supersedes": ["nouvelle"]}})
    assert error["code"] == "circular_replacement"


def test_links_add_sources_tests_references_and_decisions(repo):
    execute(repo, "record", decision("cible"))
    execute(repo, "record", decision(sources=[], tests=[], evidence=[]))
    targets = [("source", "src/envoi.py"), ("test", "tests/test_envoi.py"),
               ("issue", "https://example.invalid/issues/1"), ("decision", "cible")]
    for version, (relation, target) in enumerate(targets, 1):
        result = execute(repo, "link", {"id": "limite-essais", "author": AUTHOR, "expected_version": version,
                                        "reason": "Trace", "relation": relation, "target": target})
    assert (result["version"], result["freshness"]) == (5, "valide")
    content = execute(repo, "get", {"id": "limite-essais"})["revisions"][-1]["content"]
    assert [s["path"] for s in content["sources"]] == ["src/envoi.py"]
    assert content["links"] == [{"relation": "issue", "target": "https://example.invalid/issues/1"},
                                {"relation": "decision", "target": "cible"}]
    assert refused(repo, "link", {"id": "limite-essais", "author": AUTHOR, "expected_version": 5,
                                  "reason": "Trace", "relation": "decision", "target": "absente"})["code"] == "not_found"


@pytest.mark.parametrize("changes, code", [
    ({"options": []}, "invalid_arguments"),
    ({"options": [{"title": "A", "chosen": False, "reason": "Non"},
                  {"title": "B", "chosen": False, "reason": "Non"}]}, "incomplete_decision"),
    ({"options": [{"title": "A", "chosen": True, "reason": "Oui"},
                  {"title": "B", "chosen": True, "reason": "Oui"}]}, "incomplete_decision"),
    ({"state": "proposed", "options": [{"title": "A", "chosen": True, "reason": "Oui"},
                                       {"title": "B", "chosen": True, "reason": "Oui"}]}, "incomplete_decision"),
    ({"options": [{"title": "A", "chosen": True, "reason": "Oui"}]}, "incomplete_decision"),
    ({"options": [{"title": "A", "chosen": True}]}, "invalid_arguments"),
    ({"options": [{"title": "A", "chosen": 1, "reason": "Oui"}]}, "invalid_arguments"),
    ({"problem": "  "}, "invalid_arguments"),
    ({"title": "x" * 201}, "invalid_arguments"),
    ({"title": "\ud800"}, "invalid_arguments"),
    ({"unexpected": "x"}, "invalid_arguments"),
    ({"id": "../evasion"}, "invalid_arguments"),
    ({"id": "Majuscule"}, "invalid_arguments"),
    ({"id": "fin\n"}, "invalid_arguments"),
])
def test_incomplete_or_malformed_decisions_are_refused(repo, changes, code):
    assert refused(repo, "record", {**decision(), **changes})["code"] == code
    assert files(repo) == {}


def test_a_single_option_is_accepted_when_the_constraint_is_explained(repo):
    execute(repo, "record", decision(options=[{"title": "A", "chosen": True, "reason": "Imposé"}],
                                     sole_constraint="Format imposé par le protocole"))
    assert len(files(repo)) == 1


@pytest.mark.parametrize("path", [
    "../dehors.txt", "/etc/hosts", "src/../src/envoi.py", "src//envoi.py", "src\\envoi.py", "src", "absent.py",
    "lien/dehors.txt", ".git/config", ".GIT/config", "docs/decisions/note.md", "Docs/Decisions/note.md",
    "docs/pdd/INDEX.md", ".pdd/manifest.json", "prive/note.txt", ".env", "cle.pem",
])
def test_sources_stay_inside_the_versioned_project(repo, path):
    (repo.parent / "dehors.txt").write_text("x")
    (repo / "lien").symlink_to(repo.parent, target_is_directory=True)
    for name in ("docs/decisions/note.md", "docs/pdd/INDEX.md", ".pdd/manifest.json", "prive/note.txt", ".env", "cle.pem"):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("x")
    before = files(repo)
    assert refused(repo, "record", decision(sources=[path]))["code"] in {"invalid_path", "not_versionable"}
    assert files(repo) == before


@pytest.mark.parametrize("name", ["src/[id].py", "src/*.py", "src/avec espace é.py"])
def test_special_characters_in_source_names_are_literal(repo, name):
    (repo / name).write_text("x = 1\n")
    (repo / ".gitignore").write_text("src/i.py\n")
    result = execute(repo, "record", decision(sources=[name]))
    assert result["freshness"] == "valide"
    (repo / name).write_text("x = 2\n")
    assert execute(repo, "get", {"id": "limite-essais"})["freshness"] == "à réexaminer"


@pytest.mark.parametrize("linked", ["docs", "docs/decisions", "docs/decisions/limite-essais"])
def test_the_journal_never_follows_links(repo, linked):
    outside = repo.parent / "dehors"
    outside.mkdir()
    (repo / linked).parent.mkdir(parents=True, exist_ok=True)
    (repo / linked).symlink_to(outside, target_is_directory=True)
    assert refused(repo, "record", decision())["code"] == "invalid_path"
    assert list(outside.iterdir()) == []


def test_the_journal_belongs_to_the_root_of_the_selected_worktree(repo, monkeypatch):
    assert refused(repo / "src", "list", {})["code"] == "invalid_repository"
    assert refused(repo / "absent", "list", {})["code"] == "invalid_repository"
    other = repo.parent / "autre"
    git(repo, "worktree", "add", "-q", other, "-b", "autre")
    monkeypatch.setenv("GIT_DIR", str(repo / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(repo))
    execute(other, "record", decision())
    assert len(files(other)) == 1 and files(repo) == {}
    assert execute(repo, "list", {})["decisions"] == []


def test_ignored_journal_is_refused_because_git_would_not_keep_it(repo):
    (repo / ".gitignore").write_text("docs/\n")
    assert refused(repo, "record", decision())["code"] == "not_versionable"
    assert files(repo) == {}


def test_project_without_git_can_keep_a_journal(tmp_path):
    result = execute(tmp_path, "record", decision(sources=[], tests=[], evidence=[]))
    assert json.loads((tmp_path / result["path"]).read_text(encoding="utf-8"))["base_commit"] is None


@pytest.mark.parametrize("kind", SECRETS)
def test_secrets_are_blocked_and_never_echoed(repo, kind):
    secret = SECRETS[kind]
    for changes in ({"problem": f"Avant {secret} après"},
                    {"options": [{"title": "A", "chosen": True, "reason": secret},
                                 {"title": "B", "chosen": False, "reason": "Non"}]}):
        error = refused(repo, "record", decision(**changes))
        assert error["code"] == "secret_detected"
        assert secret not in json.dumps(error)
    assert files(repo) == {}
    error = refused(repo, "record", {**decision(), secret: "x"})
    assert secret not in json.dumps(error)


def test_ordinary_prose_about_secrets_is_accepted(repo):
    execute(repo, "record", decision(
        problem="Le token: expiration après une heure. Le mot de passe reste masqué.",
        after_expected="token = os.environ['X_TOKEN'], secret=process.env.X_SECRET et PASSWORD=${DB_PASSWORD}",
        before="Index pk_commandes_identifiant_client et risk-based-approach-to-delivery.",
        consequences="Voir https://example.invalid:8080/a@b et le commit " + "0123456789abcdef" * 2))
    assert len(files(repo)) == 1


def test_a_secret_already_present_in_a_file_is_masked_everywhere(repo):
    result = execute(repo, "record", decision())
    path = repo / result["path"]
    path.write_text(path.read_text(encoding="utf-8").replace("Un seul essai.", SECRETS["github"]), encoding="utf-8")
    shown = json.dumps([execute(repo, "get", {"id": "limite-essais"}), execute(repo, "search", {"query": "essais"})])
    assert SECRETS["github"] not in shown
    assert execute(repo, "search", {"query": SECRETS["github"]})["results"] == []


@pytest.mark.parametrize("damage", ["{", "[]", '{"schema": "pdd.decision.v1"}', "<<<<<<< HEAD\n"])
def test_damaged_history_is_reported_without_hiding_other_decisions(repo, damage):
    execute(repo, "record", decision("saine"))
    path = repo / execute(repo, "record", decision())["path"]
    path.write_text(damage)
    assert refused(repo, "get", {"id": "limite-essais"})["code"] == "invalid_history"
    listed = {d["id"]: d for d in execute(repo, "list", {})["decisions"]}
    assert listed["limite-essais"] == {"id": "limite-essais", "freshness": "inconnue", "error": "invalid_history"}
    assert (listed["saine"]["title"], listed["saine"]["freshness"]) == ("Limiter les essais", "inconnue")
    found = execute(repo, "search", {"query": "essais"})
    assert ([d["id"] for d in found["results"]], found["unreadable"]) == (["saine"], ["limite-essais"])


def test_a_missing_revision_is_a_damaged_history(repo):
    execute(repo, "record", decision())
    revise(repo, 1, title="Deux")
    (repo / "docs/decisions/limite-essais/0001.json").unlink()
    assert refused(repo, "get", {"id": "limite-essais"})["code"] == "invalid_history"
    assert refused(repo, "record", decision())["code"] == "already_exists"


def test_search_reads_current_files_and_reports_limits(repo):
    for name in ("a", "b", "c"):
        execute(repo, "record", decision(name))
    found = execute(repo, "search", {"query": 'latence "excessive" OR (', "limit": 2})
    assert found["results"] == []
    found = execute(repo, "search", {"query": "latence excessive", "limit": 2})
    assert ([d["id"] for d in found["results"]], found["truncated"]) == (["a", "b"], True)
    (repo / "src/envoi.py").write_text("ESSAIS = 9\n")
    found = execute(repo, "search", {"query": "latence"})
    assert {d["freshness"] for d in found["results"]} == {"à réexaminer"} and not found["truncated"]


def test_unknown_decision_and_operation(repo):
    assert refused(repo, "get", {"id": "absente"})["code"] == "not_found"
    assert refused(repo, "supprimer", {})["code"] == "unknown_operation"
    assert refused(repo, "get", [])["code"] == "invalid_arguments"
