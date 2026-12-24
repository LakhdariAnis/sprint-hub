"""A new project (1509): its folder, its git repo and its place in the vault."""

import asyncio
import subprocess
from pathlib import Path

import pytest

from hubd.daemon import Hub
from hubd.init import safe_folder
from hubd.states import InvalidTransition


# The same names are in NewProjectTest.kt: the app shows the folder before Anis sends.
@pytest.mark.parametrize(
    ("name", "folder"),
    [
        ("Bird house!", "bird-house"),
        ("Été 2027", "ete-2027"),
        ("  Straße -- Nr. 5 ", "stra-e-nr-5"),
        ("ros2_car", "ros2-car"),
        ("İzmir ﬁnal", "izmir-final"),
        ("../x", "x"),
        ("--help", "help"),
        ("مشروع", ""),
        ("...", ""),
        ("", ""),
    ],
)
def test_safe_folder(name: str, folder: str) -> None:
    assert safe_folder(name) == folder


def make(hub: Hub, name: str, kind: str = "personal") -> Path:
    async def main() -> Path:
        repo = hub.new_project_dir(name, kind)
        await hub.new_project(name, repo)
        return repo

    return asyncio.run(main())


@pytest.mark.parametrize(("kind", "parent"), [("personal", "Projects"), ("work", "Work")])
def test_a_project_is_made(hub: Hub, kind: str, parent: str) -> None:
    repo = make(hub, "Été 2027", kind)
    assert repo == hub.vault / "home" / parent / "ete-2027"
    head = ["git", "symbolic-ref", "--short", "HEAD"]
    assert subprocess.run(head, cwd=repo, capture_output=True, text=True).stdout == "main\n"
    assert [p.name for p in repo.iterdir()] == [".git"]
    project = hub.index.projects["ete-2027"]
    assert (project.name, project.repo, project.base) == ("Été 2027", repo, "main")
    assert hub.new_chat_dir("ete-2027", None) == repo


def test_a_taken_name_changes_nothing(hub: Hub) -> None:
    home = hub.vault / "home"
    (home / "Projects" / "FreeRtos").mkdir(parents=True)
    (home / "Projects" / "gone").symlink_to(home / "nowhere")
    (hub.vault / "projects" / "half").mkdir()
    before = sorted(hub.vault.rglob("*"))
    for name, why in (
        ("Demo", "there is already a project demo"),
        ("freertos", "there is already a folder ~/Projects/FreeRtos"),
        ("gone", "there is already a folder ~/Projects/gone"),
        ("Half", "the vault already has a folder projects/half"),
        ("مشروع", "مشروع gives no folder name"),
    ):
        with pytest.raises(InvalidTransition, match=why):
            hub.new_project_dir(name, "personal")
    assert sorted(hub.vault.rglob("*")) == before
    make(hub, "FreeRTOS", "work")  # another folder
