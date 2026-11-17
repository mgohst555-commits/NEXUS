import os
import secrets
import stat
from pathlib import Path


class WorkspaceError(Exception):
    pass


class Workspace:
    MAX_FILE_SIZE = 1_000_000

    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

        if not self.root.is_dir():
            raise WorkspaceError("Workspace root must be a directory.")

        self._directory_flags = (
            os.O_RDONLY
            | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )
        self._file_flags = (
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        )

        if not hasattr(os, "supports_dir_fd") or os.open not in os.supports_dir_fd:
            raise WorkspaceError("Secure directory operations are unavailable.")

        if os.mkdir not in os.supports_dir_fd:
            raise WorkspaceError("Secure directory creation is unavailable.")

        if os.rename not in os.supports_dir_fd:
            raise WorkspaceError("Secure atomic replacement is unavailable.")

    def _parts(self, relative_path):
        if not isinstance(relative_path, str) or not relative_path:
            raise WorkspaceError("A relative file path is required.")

        if "\x00" in relative_path or "\\" in relative_path:
            raise WorkspaceError("Invalid file path.")

        path = Path(relative_path)

        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise WorkspaceError("Path escapes the workspace.")

        if any(part in ("", ".", "..") for part in path.parts):
            raise WorkspaceError("Invalid path component.")

        return path.parts

    def _open_parent(self, parts, create=False):
        try:
            fd = os.open(self.root, self._directory_flags)
        except OSError as exc:
            raise WorkspaceError("Cannot safely open workspace.") from exc

        try:
            for part in parts[:-1]:
                try:
                    child = os.open(
                        part, self._directory_flags, dir_fd=fd
                    )
                except FileNotFoundError:
                    if not create:
                        raise WorkspaceError("Parent directory does not exist.")
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                    child = os.open(
                        part, self._directory_flags, dir_fd=fd
                    )

                os.close(fd)
                fd = child

            return fd, parts[-1]
        except WorkspaceError:
            os.close(fd)
            raise
        except OSError as exc:
            os.close(fd)
            raise WorkspaceError("Unsafe or inaccessible directory.") from exc

    def write_text(self, relative_path, content):
        if not isinstance(content, str):
            raise WorkspaceError("Content must be text.")

        data = content.encode("utf-8")

        if len(data) > self.MAX_FILE_SIZE:
            raise WorkspaceError("File exceeds the size limit.")

        parts = self._parts(relative_path)
        parent_fd, name = self._open_parent(parts, create=True)
        temp_name = ".nexus-" + secrets.token_hex(16) + ".tmp"
        temp_fd = None

        try:
            try:
                existing_fd = os.open(
                    name, self._file_flags, dir_fd=parent_fd
                )
            except FileNotFoundError:
                existing_fd = None
            except OSError as exc:
                raise WorkspaceError("Target is unsafe or inaccessible.") from exc

            if existing_fd is not None:
                try:
                    if not stat.S_ISREG(os.fstat(existing_fd).st_mode):
                        raise WorkspaceError("Target must be a regular file.")
                finally:
                    os.close(existing_fd)

            temp_fd = os.open(
                temp_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL
                | getattr(os, "O_NOFOLLOW", 0),
                0o600,
                dir_fd=parent_fd,
            )

            with os.fdopen(temp_fd, "wb") as stream:
                temp_fd = None
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())

            os.rename(
                temp_name,
                name,
                src_dir_fd=parent_fd,
                dst_dir_fd=parent_fd,
            )
            os.fsync(parent_fd)
            return "/".join(parts)

        except WorkspaceError:
            raise
        except OSError as exc:
            raise WorkspaceError("Safe file write failed.") from exc
        finally:
            if temp_fd is not None:
                os.close(temp_fd)
            try:
                os.unlink(temp_name, dir_fd=parent_fd)
            except FileNotFoundError:
                pass
            os.close(parent_fd)

    def read_text(self, relative_path):
        parts = self._parts(relative_path)
        parent_fd, name = self._open_parent(parts)

        try:
            try:
                fd = os.open(name, self._file_flags, dir_fd=parent_fd)
            except OSError as exc:
                raise WorkspaceError("File is missing or unsafe.") from exc

            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())

                if not stat.S_ISREG(info.st_mode):
                    raise WorkspaceError("Target must be a regular file.")

                if info.st_size > self.MAX_FILE_SIZE:
                    raise WorkspaceError("File exceeds the size limit.")

                data = stream.read(self.MAX_FILE_SIZE + 1)

                if len(data) > self.MAX_FILE_SIZE:
                    raise WorkspaceError("File exceeds the size limit.")

                try:
                    return data.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise WorkspaceError("File is not valid UTF-8 text.") from exc
        finally:
            os.close(parent_fd)

    def list_files(self):
        files = []

        def scan(directory_fd, prefix=""):
            for name in os.listdir(directory_fd):
                if name.startswith("."):
                    continue

                try:
                    info = os.stat(
                        name, dir_fd=directory_fd, follow_symlinks=False
                    )
                except FileNotFoundError:
                    continue

                relative = f"{prefix}/{name}" if prefix else name

                if stat.S_ISDIR(info.st_mode):
                    try:
                        child_fd = os.open(
                            name, self._directory_flags,
                            dir_fd=directory_fd,
                        )
                    except OSError:
                        continue

                    try:
                        scan(child_fd, relative)
                    finally:
                        os.close(child_fd)

                elif stat.S_ISREG(info.st_mode):
                    files.append(relative)

        try:
            root_fd = os.open(self.root, self._directory_flags)
            try:
                scan(root_fd)
            finally:
                os.close(root_fd)
        except OSError as exc:
            raise WorkspaceError("Cannot safely list workspace.") from exc

        return sorted(files)
