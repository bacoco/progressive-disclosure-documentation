import json
import shutil

import pytest

from pdd.decisions import execute
from test_decisions import decision, files, git, refused, repo, revise
from test_decisions_integrity import change, edit, freshness, link

SECRET = "real" + "secret99"
ALONE = [
    "token = os.getenv('T')", "token = os.environ['X_TOKEN']", 'token = os.environ.get("X_TOKEN")',
    "password = process.env.PW;\nconst delai = 3", "password = process.env['PW']", "PASSWORD=${DB_PASSWORD}",
    'PASSWORD="${DB_PASSWORD}"\nUSER=demo', "token = os.getenv('T')\n\nLe jeton vient de l'hôte.",
    '{"token": "${TOKEN2}", "hote": "x"}', '{\n  "env": {\n    "token": "${TOKEN}",\n    "hote": "x"\n  }\n}',
    "Le code lit `token = os.environ['X_TOKEN']` au démarrage.", "connexion(token=os.getenv('T'), delai=3)",
]
FALLBACKS = [
    "token = os.getenv('T', '{}')", "password = process.env.PW || '{}'", "token = os.environ['X'] or '{}'",
    "PASSWORD=${{DB}}{}", "PASSWORD=${{A}} || '{}'", "PASSWORD=${{DB:-{}}}", 'PASSWORD="${{DB}}{}"',
    'PASSWORD="${{DB}}"{}', "password: process.env.PW || '{}'", "password = process.env.PW ?? '{}'",
    "password = process.env.PW\n  || '{}'", "token = os.environ.get('T', '{}')", "token = os.environ['X']\\\n or '{}'",
    "token = os.environ['X'] if x else '{}'", "token = os.environ['X'], '{}'", "PASSWORD=${{DB}} {}",
    "token = os.getenv('T')\n    or '{}'", '{{"token": "${{T}}" + "{}"}}', "token = process.env.T, '{}'",
]


@pytest.mark.parametrize("text", ALONE)
def test_a_reference_to_the_environment_alone_is_accepted_and_shown(repo, text):
    execute(repo, "record", decision(problem=text))
    assert execute(repo, "get", {"id": "limite-essais"})["revisions"][0]["content"]["problem"] == text


@pytest.mark.parametrize("form", FALLBACKS)
def test_a_secret_beside_a_reference_to_the_environment_is_refused_and_masked(repo, form):
    text = "Avant\n" + form.format(SECRET)
    error = refused(repo, "record", decision(problem=text))
    assert (error["code"], error["details"]["kind"]) == ("secret_detected", "environment_fallback")
    path = execute(repo, "record", decision())["path"]
    edit(repo, path, lambda content: content.update(problem=text))
    assert SECRET not in json.dumps(execute(repo, "get", {"id": "limite-essais"}))


def option(title, chosen, reason):
    return {"title": title, "chosen": chosen, "reason": reason}


@pytest.mark.parametrize("titles", [("Limite", "Limite"), ("Limite", " limite "), ("Limite haute", "Limite  haute"),
                                    ("Limite 1", "Limite １")])
@pytest.mark.parametrize("state", ["accepted", "proposed"])
def test_options_that_cannot_be_told_apart_are_refused(repo, titles, state):
    options = [option(titles[0], True, "Rapide"), option(titles[1], False, "Lent")]
    assert refused(repo, "record", decision(state=state, options=options))["code"] == "ambiguous_options"
    assert files(repo) == {}
    execute(repo, "record", decision())
    before = files(repo)
    assert refused(repo, "revise", change("limite-essais", 1, options=options))["code"] == "ambiguous_options"
    assert files(repo) == before


def ambiguous(repo):
    path = execute(repo, "record", decision(after_observed="Rapide observé.", options=[
        option("Limite", True, "Rapide"), option("Autre", False, "Lent")]))["path"]
    edit(repo, path, lambda content: content["options"][1].update(title="Limite"))


def test_an_ambiguous_decision_already_stored_stays_readable_but_not_valid(repo):
    ambiguous(repo)
    execute(repo, "record", decision("autre"))
    view = execute(repo, "get", {"id": "limite-essais"})
    assert (view["freshness"], view["stale_evidence"], view["unreadable"]) == ("à réexaminer", [0], [])
    assert freshness(repo) == {"autre": "valide", "limite-essais": "à réexaminer"}
    error = refused(repo, "link", link("limite-essais", 1, "issue", "https://example.invalid/1"))
    assert error["code"] == "ambiguous_options"


def test_an_ambiguous_decision_without_evidence_is_not_valid_either(repo):
    path = execute(repo, "record", decision(evidence=[]))["path"]
    assert freshness(repo) == {"limite-essais": "valide"}
    edit(repo, path, lambda content: [option.update(title="Limite") for option in content["options"]])
    assert freshness(repo) == {"limite-essais": "à réexaminer"}


@pytest.mark.parametrize("first", [True, False])
def test_naming_ambiguous_options_does_not_revive_the_earlier_evidence(repo, first):
    ambiguous(repo)
    options = [option("Limite" if first else "Limite disque", first, "Rapide"),
               option("Limite mémoire" if first else "Limite", not first, "Lent")]
    assert revise(repo, 1, options=options)["freshness"] == "à réexaminer"
    view = execute(repo, "get", {"id": "limite-essais"})
    assert view["stale_evidence"] == [0] and "after_observed" not in view["revisions"][-1]["content"]
    evidence = [{"command": "pytest", "result": "passed", "summary": "Relancé"}]
    assert revise(repo, 2, evidence=evidence)["freshness"] == "valide"


@pytest.fixture
def replaced(repo):
    execute(repo, "record", decision("a"))
    execute(repo, "record", decision("b"))
    execute(repo, "revise", change("b", 1, supersedes=["a"]))
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Decisions")
    assert freshness(repo) == {"a": "remplacée", "b": "valide"}
    return repo


@pytest.mark.parametrize("staged", [False, True])
def test_a_version_missing_from_the_files_is_reported_and_its_number_is_not_reused(replaced, tmp_path, staged):
    path = replaced / "docs/decisions/b/0002.json"
    shutil.move(path, tmp_path / "ailleurs.json")
    if staged:
        git(replaced, "add", "-A")
    before = files(replaced)
    error = refused(replaced, "get", {"id": "b"})
    assert (error["code"], error["details"]) == ("missing_revision", {"id": "b", "versions": [2]})
    assert execute(replaced, "get", {"id": "a"})["unreadable"] == ["b"]
    assert execute(replaced, "list", {})["decisions"][1] == {"id": "b", "freshness": "inconnue", "error": "missing_revision"}
    assert freshness(replaced) == {"a": "inconnue", "b": "inconnue"}
    for operation, arguments in (("revise", change("b", 1, title="Autre")), ("link", link("b", 1, "issue", "x"))):
        assert refused(replaced, operation, arguments)["code"] == "missing_revision"
    assert files(replaced) == before
    shutil.move(tmp_path / "ailleurs.json", path)
    assert freshness(replaced) == {"a": "remplacée", "b": "valide"}
    assert execute(replaced, "revise", change("b", 2, title="Suite"))["version"] == 3


def test_a_decision_missing_entirely_is_not_recorded_again(replaced, tmp_path):
    shutil.move(replaced / "docs/decisions/b", tmp_path / "b")
    assert freshness(replaced) == {"a": "inconnue", "b": "inconnue"}
    assert refused(replaced, "record", decision("b"))["code"] == "missing_revision"
    assert not (replaced / "docs/decisions/b").exists()


def test_a_decision_added_to_git_but_not_committed_is_not_recorded_again(repo):
    path = repo / execute(repo, "record", decision())["path"]
    git(repo, "add", ".")
    path.unlink()
    assert refused(repo, "record", decision())["code"] == "missing_revision"
    assert not path.exists()


def test_a_number_deleted_in_an_earlier_commit_is_not_reused(replaced):
    git(replaced, "rm", "-q", "docs/decisions/b/0002.json")
    git(replaced, "commit", "-qm", "Remove")
    assert execute(replaced, "get", {"id": "b"})["version"] == 1
    error = refused(replaced, "revise", change("b", 1, title="Autre"))
    assert (error["code"], error["details"]) == ("missing_revision", {"id": "b", "versions": [2]})
    assert not (replaced / "docs/decisions/b/0002.json").exists()
    git(replaced, "revert", "--no-edit", "HEAD")
    assert execute(replaced, "revise", change("b", 2, title="Suite"))["version"] == 3


def test_a_version_never_added_to_git_can_be_removed(repo):
    execute(repo, "record", decision())
    revise(repo, 1, title="Brouillon")
    (repo / "docs/decisions/limite-essais/0002.json").unlink()
    assert revise(repo, 1, title="Autre")["version"] == 2


def test_a_file_in_place_of_a_decision_folder_is_named_as_the_problem(repo):
    (repo / "docs/decisions").mkdir(parents=True)
    (repo / "docs/decisions/limite-essais").write_text("Note personnelle\n")
    assert refused(repo, "record", decision())["code"] == "invalid_path"
    assert files(repo) == {"limite-essais": b"Note personnelle\n"}
