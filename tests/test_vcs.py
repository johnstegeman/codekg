from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from codekg.domain.vcs import ChangedFileStatus, RevisionMeta, VcsBackend
from codekg.vcs import VcsError, build_vcs_adapter, detect_backend
from codekg.vcs.git import GitAdapter
from codekg.vcs.jj import JjAdapter


@dataclass
class FakeCommandResult:
    args: list[str]
    returncode: int
    stdout: str | bytes
    stderr: str | bytes = ""


def test_detect_backend_prefers_jj(tmp_path: Path) -> None:
    (tmp_path / ".jj").mkdir()
    (tmp_path / ".git").mkdir()

    assert detect_backend(tmp_path) == VcsBackend.JJ


def test_detect_backend_raises_without_supported_vcs(tmp_path: Path) -> None:
    with pytest.raises(VcsError):
        detect_backend(tmp_path)


def test_build_vcs_adapter_auto_uses_detected_backend(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()

    adapter = build_vcs_adapter(tmp_path, VcsBackend.AUTO)

    assert isinstance(adapter, GitAdapter)


def test_build_vcs_adapter_explicit_jj() -> None:
    adapter = build_vcs_adapter(Path("/repo"), VcsBackend.JJ)

    assert isinstance(adapter, JjAdapter)


def test_build_vcs_adapter_rejects_unknown_backend() -> None:
    with pytest.raises(VcsError, match="Unsupported backend"):
        build_vcs_adapter(Path("/repo"), "svn")  # type: ignore[arg-type]


def test_git_adapter_list_revisions() -> None:
    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(
            args=args,
            returncode=0,
            stdout=(
                "abc123\x1fbase1 base2\x1fAlice\x1falice@example.com\x1f"
                "2026-04-24T12:00:00Z\x1fAdd parser\n"
            ),
        )

    revisions = GitAdapter(runner=runner).list_revisions(Path("/repo"), limit=5)

    assert revisions == [
        RevisionMeta(
            revision_id="abc123",
            parents=("base1", "base2"),
            author_name="Alice",
            author_email="alice@example.com",
            timestamp="2026-04-24T12:00:00Z",
            summary="Add parser",
            change_id=None,
        )
    ]


def test_git_adapter_list_revisions_uses_range() -> None:
    captured: dict[str, object] = {}

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        captured["args"] = args
        return FakeCommandResult(args=args, returncode=0, stdout="")

    GitAdapter(runner=runner).list_revisions(
        Path("/repo"),
        limit=5,
        from_revision="base",
        to_revision="head",
    )

    assert captured["args"][3] == "log"
    assert captured["args"][4] == "base..head"


def test_git_adapter_get_changed_files() -> None:
    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(
            args=args,
            returncode=0,
            stdout="A\tnew.py\nM\tmod.py\nD\told.py\nR100\tfrom.py\tto.py\n",
        )

    changed_files = GitAdapter(runner=runner).get_changed_files(Path("/repo"), "abc123")

    assert changed_files[0].status == ChangedFileStatus.ADDED
    assert changed_files[0].path == "new.py"
    assert changed_files[1].status == ChangedFileStatus.MODIFIED
    assert changed_files[2].status == ChangedFileStatus.DELETED
    assert changed_files[3].status == ChangedFileStatus.RENAMED
    assert changed_files[3].old_path == "from.py"
    assert changed_files[3].path == "to.py"


def test_git_adapter_get_changed_files_supports_copy_and_unknown() -> None:
    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(
            args=args,
            returncode=0,
            stdout="C100\tfrom.py\tcopy.py\nT\todd.py\n",
        )

    changed_files = GitAdapter(runner=runner).get_changed_files(Path("/repo"), "abc123")

    assert changed_files[0].status == ChangedFileStatus.COPIED
    assert changed_files[0].old_path == "from.py"
    assert changed_files[0].path == "copy.py"
    assert changed_files[1].status == ChangedFileStatus.UNKNOWN
    assert changed_files[1].path == "odd.py"


def test_git_adapter_read_file() -> None:
    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        assert text is False
        return FakeCommandResult(args=args, returncode=0, stdout=b"print('hi')\n")

    contents = GitAdapter(runner=runner).read_file(Path("/repo"), "abc123", "app.py")

    assert contents == b"print('hi')\n"


def test_git_adapter_list_files() -> None:
    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(args=args, returncode=0, stdout="src/app.py\npyproject.toml\n")

    files = GitAdapter(runner=runner).list_files(Path("/repo"), "abc123")

    assert files == ["src/app.py", "pyproject.toml"]


def test_jj_adapter_list_revisions() -> None:
    repo = Path("/repo")

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        assert cwd == repo.resolve()
        return FakeCommandResult(
            args=args,
            returncode=0,
            stdout=(
                "zzzz\x1fdeadbeef\x1fAdd parser\x1fAlice\x1falice@example.com\x1f"
                "2026-04-24T12:00:00Z\x1fbase1 base2\n"
            ),
        )

    revisions = JjAdapter(runner=runner).list_revisions(repo, limit=5)

    assert revisions[0].change_id == "zzzz"
    assert revisions[0].revision_id == "deadbeef"
    assert revisions[0].parents == ("base1", "base2")
    assert revisions[0].summary == "Add parser"


def test_jj_adapter_list_revisions_uses_range() -> None:
    captured: dict[str, object] = {}

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        captured["args"] = args
        return FakeCommandResult(args=args, returncode=0, stdout="")

    JjAdapter(runner=runner).list_revisions(
        Path("/repo"),
        limit=5,
        from_revision="base",
        to_revision="head",
    )

    assert "--revision" in captured["args"]
    revision_index = captured["args"].index("--revision")
    assert captured["args"][revision_index + 1] == "base::head"


def test_jj_adapter_get_changed_files() -> None:
    repo = Path("/repo")

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        assert cwd == repo.resolve()
        return FakeCommandResult(
            args=args,
            returncode=0,
            stdout="A src/new.py\nM src/mod.py\nD src/old.py\n",
        )

    changed_files = JjAdapter(runner=runner).get_changed_files(repo, "zzzz")

    assert [item.status for item in changed_files] == [
        ChangedFileStatus.ADDED,
        ChangedFileStatus.MODIFIED,
        ChangedFileStatus.DELETED,
    ]


def test_jj_adapter_normalizes_repo_prefixed_changed_files() -> None:
    repo = Path("/tmp/repo")

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(
            args=args,
            returncode=0,
            stdout="M /tmp/repo/src/main.rs\nA /tmp/repo/.env\n",
        )

    changed_files = JjAdapter(runner=runner).get_changed_files(repo, "zzzz")

    assert [item.path for item in changed_files] == ["src/main.rs", ".env"]


def test_jj_adapter_normalizes_relative_repo_prefixed_changed_files() -> None:
    repo = Path("../../repo")

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(
            args=args,
            returncode=0,
            stdout="M ../../repo/src/main.rs\nA ../../repo/.env\n",
        )

    changed_files = JjAdapter(runner=runner).get_changed_files(repo, "zzzz")

    assert [item.path for item in changed_files] == ["src/main.rs", ".env"]


def test_jj_adapter_read_file() -> None:
    repo = Path("/repo")

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        assert cwd == repo.resolve()
        assert text is False
        assert args[-1] == "root:src/app.py"
        return FakeCommandResult(args=args, returncode=0, stdout=b"content")

    contents = JjAdapter(runner=runner).read_file(repo, "zzzz", "src/app.py")

    assert contents == b"content"


def test_jj_adapter_list_files() -> None:
    repo = Path("/repo")

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        assert cwd == repo.resolve()
        return FakeCommandResult(args=args, returncode=0, stdout="src/app.py\n.env\n")

    files = JjAdapter(runner=runner).list_files(repo, "zzzz")

    assert files == ["src/app.py", ".env"]


def test_jj_adapter_list_files_normalizes_repo_prefixed_paths() -> None:
    repo = Path("/tmp/repo")

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(
            args=args,
            returncode=0,
            stdout="/tmp/repo/src/app.py\n/tmp/repo/.env\n",
        )

    files = JjAdapter(runner=runner).list_files(repo, "zzzz")

    assert files == ["src/app.py", ".env"]


def test_jj_adapter_list_files_normalizes_relative_repo_prefixed_paths() -> None:
    repo = Path("../../repo")

    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(
            args=args,
            returncode=0,
            stdout="../../repo/src/app.py\n../../repo/.env\n",
        )

    files = JjAdapter(runner=runner).list_files(repo, "zzzz")

    assert files == ["src/app.py", ".env"]


def test_vcs_adapter_raises_on_command_failure() -> None:
    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(args=args, returncode=1, stdout="", stderr="boom")

    with pytest.raises(VcsError, match="boom"):
        GitAdapter(runner=runner).list_revisions(Path("/repo"), limit=1)


def test_jj_adapter_raises_on_bytes_stderr() -> None:
    def runner(args: list[str], *, cwd=None, text=True) -> FakeCommandResult:
        return FakeCommandResult(args=args, returncode=1, stdout=b"", stderr=b"bad")

    with pytest.raises(VcsError, match="bad"):
        JjAdapter(runner=runner).read_file(Path("/repo"), "zzzz", "src/app.py")
