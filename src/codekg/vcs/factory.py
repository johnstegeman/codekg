from __future__ import annotations

from pathlib import Path

from codekg.domain.vcs import VcsBackend
from codekg.vcs.base import VcsAdapter, VcsError
from codekg.vcs.git import GitAdapter
from codekg.vcs.jj import JjAdapter


def detect_backend(repo_path: Path) -> VcsBackend:
    if (repo_path / ".jj").exists():
        return VcsBackend.JJ
    if (repo_path / ".git").exists():
        return VcsBackend.GIT
    raise VcsError(f"No supported VCS metadata found in {repo_path}")


def build_vcs_adapter(repo_path: Path, backend: VcsBackend) -> VcsAdapter:
    resolved_backend = detect_backend(repo_path) if backend == VcsBackend.AUTO else backend
    if resolved_backend == VcsBackend.JJ:
        return JjAdapter()
    if resolved_backend == VcsBackend.GIT:
        return GitAdapter()
    raise VcsError(f"Unsupported backend: {resolved_backend}")
