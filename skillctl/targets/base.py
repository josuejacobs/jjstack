"""Abstract base class and filesystem utilities for committed target tree generators."""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from ..model import AgentDef, CanonicalPlugin, GenerateResult, Skill, TreeDiff

IGNORED_NAMES = {".DS_Store", "__pycache__", ".git"}
IGNORED_SUFFIXES = {".pyc", ".pyo"}


class TargetGenerator(ABC):
    """Base interface implemented by each harness target generator."""

    name: str
    description: str
    implemented: bool = True

    @abstractmethod
    def render_skill_frontmatter(self, skill: Skill) -> dict[str, Any]:
        """Produce normalized target-specific frontmatter for a skill."""

    @abstractmethod
    def render_agent_frontmatter(self, agent: AgentDef) -> dict[str, Any]:
        """Produce normalized target-specific frontmatter for a subagent."""

    def plugin_output_dir(self, plugin: CanonicalPlugin, targets_root: Path) -> Path:
        """Return the committed plugin root path for this target (e.g. `targets/agy/jjstack`)."""
        return targets_root / self.name / plugin.config.name

    @abstractmethod
    def generate_into(self, plugin: CanonicalPlugin, plugin_root: Path) -> GenerateResult:
        """Write a complete, deterministic target plugin tree into `plugin_root`."""

    @abstractmethod
    def install_command(self, plugin: CanonicalPlugin, targets_root: Path) -> list[str]:
        """Return the primary native CLI command used to install this target's generated plugin tree."""

    def install_commands(self, plugin: CanonicalPlugin, targets_root: Path) -> list[list[str]]:
        """Return the ordered list of native CLI commands to install this target's plugin."""
        return [self.install_command(plugin, targets_root)]

    def generate(
        self,
        plugin: CanonicalPlugin,
        targets_root: Path,
        *,
        check: bool = False,
    ) -> tuple[GenerateResult, TreeDiff]:
        """Generate the target tree into `targets_root / self.name / <plugin>` (or verify with `--check`)."""
        committed_dir = self.plugin_output_dir(plugin, targets_root)

        if check:
            with tempfile.TemporaryDirectory(prefix=f"jjstack-{self.name}-") as tmp:
                staged_dir = Path(tmp) / plugin.config.name
                staged_dir.mkdir(parents=True, exist_ok=True)
                staged_result = self.generate_into(plugin, staged_dir)
                diff = diff_directories(committed_dir, staged_dir)
            staged_result.plugin_root = committed_dir
            return staged_result, diff

        # Stage inside `committed_dir.parent` so the final swap is same-filesystem and atomic
        committed_dir.parent.mkdir(parents=True, exist_ok=True)
        stage_parent = Path(tempfile.mkdtemp(prefix=f".{plugin.config.name}.stage-", dir=committed_dir.parent))
        staged_dir = stage_parent / plugin.config.name
        backup_dir: Path | None = None
        try:
            staged_dir.mkdir(parents=True, exist_ok=True)
            staged_result = self.generate_into(plugin, staged_dir)
            diff = diff_directories(committed_dir, staged_dir)

            if committed_dir.exists() or committed_dir.is_symlink():
                backup_parent = Path(
                    tempfile.mkdtemp(prefix=f".{plugin.config.name}.backup-", dir=committed_dir.parent)
                )
                backup_dir = backup_parent / plugin.config.name
                os.replace(committed_dir, backup_dir)

            try:
                os.replace(staged_dir, committed_dir)
            except BaseException:
                if backup_dir is not None and (backup_dir.exists() or backup_dir.is_symlink()):
                    os.replace(backup_dir, committed_dir)
                raise

            if backup_dir is not None:
                _remove_any(backup_dir.parent)
        finally:
            if stage_parent.exists():
                _remove_any(stage_parent)

        staged_result.plugin_root = committed_dir
        return staged_result, diff


def _remove_any(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def copy_skill_assets(skill: Skill, dest_dir: Path, rendered_skill_md: str) -> None:
    """Copy a skill directory to `dest_dir`, writing normalized `SKILL.md` and rejecting symlinks."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / "SKILL.md").write_text(rendered_skill_md, encoding="utf-8")

    for item in sorted(skill.path.iterdir(), key=lambda p: p.name):
        if item.name == "SKILL.md" or item.name in IGNORED_NAMES:
            continue
        if item.suffix in IGNORED_SUFFIXES:
            continue
        if item.is_symlink():
            raise ValueError(f"Symlink not allowed in skill '{skill.slug}': {item}")
        target_path = dest_dir / item.name
        if item.is_dir():
            copy_tree_filtered(item, target_path)
        elif item.is_file():
            shutil.copy2(item, target_path)


def copy_tree_filtered(src: Path, dst: Path) -> None:
    """Recursively copy a directory preserving file modes while rejecting symlinks and junk files."""
    dst.mkdir(parents=True, exist_ok=True)
    for entry in sorted(src.iterdir(), key=lambda p: p.name):
        if entry.name in IGNORED_NAMES or entry.suffix in IGNORED_SUFFIXES:
            continue
        if entry.is_symlink():
            raise ValueError(f"Symlink not allowed during target generation: {entry}")
        target = dst / entry.name
        if entry.is_dir():
            copy_tree_filtered(entry, target)
        elif entry.is_file():
            shutil.copy2(entry, target)


def _snapshot_tree(root: Path) -> dict[str, tuple[bytes, bool]]:
    """Map relative POSIX paths under `root` to `(content_bytes, is_executable)` without following symlinks."""
    if root.is_symlink():
        return {"<root-symlink>": (os.readlink(root).encode("utf-8"), False)}
    if not root.is_dir():
        return {}

    snap: dict[str, tuple[bytes, bool]] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur = Path(dirpath)
        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            if dname in IGNORED_NAMES:
                continue
            dpath = cur / dname
            if dpath.is_symlink():
                rel = dpath.relative_to(root).as_posix()
                snap[rel] = (b"__SYMLINK__:" + os.readlink(dpath).encode("utf-8"), False)
            else:
                kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if fname in IGNORED_NAMES or Path(fname).suffix in IGNORED_SUFFIXES:
                continue
            fpath = cur / fname
            rel = fpath.relative_to(root).as_posix()
            st = os.lstat(fpath)
            if stat.S_ISLNK(st.st_mode):
                snap[rel] = (b"__SYMLINK__:" + os.readlink(fpath).encode("utf-8"), False)
            else:
                is_exec = bool(st.st_mode & stat.S_IXUSR)
                snap[rel] = (fpath.read_bytes(), is_exec)
    return snap


def diff_directories(existing_dir: Path, expected_dir: Path) -> TreeDiff:
    """Compare an existing committed target tree against a freshly generated tree."""
    old = _snapshot_tree(existing_dir)
    new = _snapshot_tree(expected_dir)

    added = tuple(sorted(k for k in new if k not in old))
    removed = tuple(sorted(k for k in old if k not in new))
    modified: list[str] = []
    mode_changed: list[str] = []

    for rel in sorted(k for k in new if k in old):
        old_bytes, old_exec = old[rel]
        new_bytes, new_exec = new[rel]
        if old_bytes != new_bytes:
            modified.append(rel)
        elif old_exec != new_exec:
            mode_changed.append(rel)

    return TreeDiff(
        added=added,
        removed=removed,
        modified=tuple(modified),
        mode_changed=tuple(mode_changed),
    )
