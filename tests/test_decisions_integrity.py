import json
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from pdd import decision_store, decisions
from pdd.decisions import DecisionError, execute
from test_decisions import AUTHOR, decision, files, refused, repo, revise


def change(identifier, version, **changes):
    return {"id": identifier, "author": AUTHOR, "expected_version": version, "reason": "Essai", "changes": changes}


def link(identifier, version, relation, target):
    return {"id": identifier, "author": AUTHOR, "expected_version": version, "reason": "Trace",
            "relation": relation, "target": target}


def edit(repo, path, modify):
    stored = json.loads((repo / path).read_text(encoding="utf-8"))
    modify(stored["content"])
    (repo / path).write_text(json.dumps(stored), encoding="utf-8")


def freshness(repo):
    return {item["id"]: item["freshness"] for item in execute(repo, "list", {})["decisions"]}


@pytest.mark.parametrize("kind, full, relation, target", [
    ("links", [{"relation": "issue", "target": "x"}] * 200, "issue", "y"),
    ("sources", [{"path": f"src/{n}.py", "sha256": "0" * 64} for n in range(100)], "source", "src/envoi.py"),
    ("tests", [{"path": f"tests/{n}.py", "sha256": "0" * 64} for n in range(100)], "test", "tests/test_envoi.py"),
])
def test_a_change_that_would_exceed_the_stored_format_is_refused_before_writing(repo, kind, full, relation, target):
    path = execute(repo, "record", decision())["path"]
    edit(repo, path, lambda content: content.update({kind: full[1:]}))
    assert execute(repo, "link", link("limite-essais", 1, relation, target))["version"] == 2
    before = files(repo)
    error = refused(repo, "link", link("limite-essais", 2, relation, target + "z" if kind == "links" else ".gitignore"))
    assert (error["code"], error["details"]) == ("invalid_decision", {"field": f"content.{kind}", "rule": "maxItems"})
    assert files(repo) == before
    assert execute(repo, "get", {"id": "limite-essais"})["version"] == 2


def test_simultaneous_replacements_cannot_replace_each_other(repo, monkeypatch):
    execute(repo, "record", decision("a"))
    execute(repo, "record", decision("b"))
    barrier, publish = threading.Barrier(2), decisions.publish

    def together(*arguments):
        try:
            barrier.wait(timeout=1)
        except threading.BrokenBarrierError:
            pass
        return publish(*arguments)

    monkeypatch.setattr(decisions, "publish", together)

    def write(pair):
        try:
            return execute(repo, "revise", change(pair[0], 1, supersedes=[pair[1]]))["version"]
        except DecisionError as error:
            return error.code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(write, [("a", "b"), ("b", "a")]))
    assert sorted(map(str, results)) == ["2", "circular_replacement"]
    assert sorted(freshness(repo).values()) == ["remplacée", "valide"]


def test_a_replacement_is_refused_when_the_system_cannot_lock(repo, monkeypatch):
    execute(repo, "record", decision("a"))
    monkeypatch.setattr(decision_store, "fcntl", None)
    assert refused(repo, "record", decision("b", supersedes=["a"]))["code"] == "lock_unavailable"
    assert execute(repo, "record", decision("b"))["version"] == 1


def test_replacements_merged_from_two_branches_are_not_both_settled(repo, tmp_path):
    execute(repo, "record", decision("a"))
    execute(repo, "record", decision("b"))
    other = tmp_path / "autre"
    shutil.copytree(repo, other)
    execute(repo, "revise", change("a", 1, supersedes=["b"]))
    execute(other, "revise", change("b", 1, supersedes=["a"]))
    shutil.copy(other / "docs/decisions/b/0002.json", repo / "docs/decisions/b/0002.json")
    assert freshness(repo) == {"a": "à réexaminer", "b": "à réexaminer"}
    assert execute(repo, "get", {"id": "a"})["superseded_by"] == ["b"]
    assert execute(repo, "revise", change("b", 2, supersedes=[]))["version"] == 3
    assert freshness(repo) == {"a": "valide", "b": "remplacée"}


@pytest.mark.parametrize("modify", [
    lambda content: [option.update(chosen=False) for option in content["options"]],
    lambda content: [option.update(chosen=True) for option in content["options"]],
    lambda content: content.update(options=content["options"][:1]),
])
def test_a_stored_decision_that_breaks_the_rules_of_choice_is_not_accepted(repo, modify):
    path = execute(repo, "record", decision())["path"]
    edit(repo, path, modify)
    assert refused(repo, "get", {"id": "limite-essais"})["code"] == "invalid_history"
    assert freshness(repo) == {"limite-essais": "inconnue"}


def flipped(content):
    return [{**option, "chosen": not option["chosen"]} for option in content["options"]]


def test_another_choice_needs_new_evidence_and_a_new_observation(repo):
    execute(repo, "record", decision(after_observed="Trois essais observés."))
    assert revise(repo, 1, title="Titre seul")["freshness"] == "valide"
    view = execute(repo, "get", {"id": "limite-essais"})
    assert view["revisions"][-1]["content"]["after_observed"] == "Trois essais observés."
    result = revise(repo, 2, options=flipped(decision()), after_expected="Cinq essais au plus.")
    assert result["freshness"] == "à réexaminer"
    view = execute(repo, "get", {"id": "limite-essais"})
    assert view["stale_evidence"] == [0]
    assert "after_observed" not in view["revisions"][-1]["content"]
    assert view["revisions"][0]["content"]["after_observed"] == "Trois essais observés."
    evidence = [{"command": "pytest", "result": "passed", "summary": "Cinq essais"}]
    result = revise(repo, 3, evidence=evidence, after_observed="Cinq essais observés.")
    assert result["freshness"] == "valide"


def test_a_choice_inverted_by_hand_makes_its_evidence_stale(repo):
    path = execute(repo, "record", decision())["path"]
    edit(repo, path, lambda content: content.update(options=flipped(content)))
    view = execute(repo, "get", {"id": "limite-essais"})
    assert (view["freshness"], view["stale_evidence"]) == ("à réexaminer", [0])


def damage(repo, kind):
    path = repo / "docs/decisions/nouvelle/0001.json"
    if kind == "conflict":
        path.write_text("<<<<<<< HEAD\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    elif kind == "unreadable file":
        path.chmod(0)
    elif kind == "folder instead of a file":
        path.unlink()
        path.mkdir()
    else:
        path.parent.chmod(0)
    return path


DAMAGES = ["conflict", "unreadable file", "folder instead of a file", "unreadable folder"]


@pytest.mark.parametrize("kind", DAMAGES)
def test_an_unreadable_replacement_never_makes_the_older_decision_valid_again(repo, kind):
    execute(repo, "record", decision("ancienne"))
    execute(repo, "record", decision("nouvelle", supersedes=["ancienne"]))
    path = damage(repo, kind)
    try:
        view = execute(repo, "get", {"id": "ancienne"})
        assert (view["freshness"], view["superseded_by"], view["unreadable"]) == ("inconnue", [], ["nouvelle"])
        assert freshness(repo) == {"ancienne": "inconnue", "nouvelle": "inconnue"}
        found = execute(repo, "search", {"query": "essais"})
        assert ([item["freshness"] for item in found["results"]], found["unreadable"]) == (["inconnue"], ["nouvelle"])
    finally:
        path.parent.chmod(0o755)
        path.chmod(0o755)


@pytest.mark.parametrize("kind", DAMAGES)
def test_a_successful_write_is_never_reported_as_a_failure(repo, kind):
    execute(repo, "record", decision("nouvelle"))
    path = damage(repo, kind)
    try:
        assert execute(repo, "record", decision())["version"] == 1
        assert revise(repo, 1, title="Deux")["version"] == 2
        assert execute(repo, "get", {"id": "limite-essais"})["version"] == 2
    finally:
        path.parent.chmod(0o755)
        path.chmod(0o755)


def test_an_existing_temporary_file_is_never_removed(repo, monkeypatch):
    monkeypatch.setattr(decision_store.uuid, "uuid4", lambda: SimpleNamespace(hex="occupe"))
    existing = repo / "docs/decisions/limite-essais/.0001.json.occupe.tmp"
    existing.parent.mkdir(parents=True)
    existing.write_text("Travail d'une autre personne.\n")
    assert refused(repo, "record", decision())["code"] == "io_error"
    assert files(repo) == {"limite-essais/.0001.json.occupe.tmp": b"Travail d'une autre personne.\n"}
