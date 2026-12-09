"""The path sandbox: every file tool resolves inside the fixture root.

Three escape classes are rejected with typed errors, in this order:

1. absolute paths (POSIX, Windows drive or UNC),
2. any ``..`` component, even one that would resolve back inside,
3. symlinks whose target resolves outside the root.

The root itself is resolved once at construction, so a symlinked fixture
directory cannot widen the sandbox later.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath

from sentinel.tools.errors import (
    AbsolutePathError,
    InvalidPathError,
    ParentTraversalError,
    PathNotFoundError,
    SymlinkEscapeError,
)


class PathSandbox:
    """Resolve fixture-relative paths, refusing every escape."""

    def __init__(self, root: str | Path) -> None:
        root_path = Path(root)
        if not root_path.is_dir():
            raise NotADirectoryError(f"sandbox root is not a directory: {root_path}")
        self._root = root_path.resolve()

    @property
    def root(self) -> Path:
        """The canonical sandbox root."""
        return self._root

    def resolve(self, relative: str) -> Path:
        """Return the canonical path for ``relative`` or raise a typed error.

        ``"."`` resolves to the root itself; callers that need a file or a
        directory check the result and raise their own typed error.
        """
        if not isinstance(relative, str) or not relative:
            raise InvalidPathError("path must be a non-empty string")
        if "\x00" in relative:
            raise InvalidPathError("path must not contain NUL bytes")

        posix = PurePosixPath(relative)
        windows = PureWindowsPath(relative)
        if posix.is_absolute() or windows.is_absolute() or windows.drive:
            raise AbsolutePathError(f"absolute paths are not allowed: {relative!r}")
        if "\\" in relative:
            raise InvalidPathError(f"path must use POSIX separators: {relative!r}")
        if any(part == ".." for part in posix.parts):
            raise ParentTraversalError(f"parent traversal is not allowed: {relative!r}")

        candidate = self._root.joinpath(*posix.parts)
        try:
            resolved = candidate.resolve(strict=True)
        except FileNotFoundError as exc:
            raise PathNotFoundError(f"no such fixture path: {relative!r}") from exc
        except OSError as exc:
            raise InvalidPathError(f"cannot resolve {relative!r}: {exc}") from exc

        if not resolved.is_relative_to(self._root):
            raise SymlinkEscapeError(f"path escapes the fixture root: {relative!r}")
        return resolved
