"""Where Console keeps its runtime files (sockets, locks, logs, small JSON state)."""

import os
import stat

APP_ID = "console-capture"


def _private_dir(path):
    """Create path as a directory only this user can enter, or accept it when it already is
    one: a symlink, another owner or a directory others can write to is refused."""
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise RuntimeError("%s is not a directory of this user; remove it and try again" % path)
    if st.st_mode & 0o077:
        os.chmod(path, 0o700)
    return path


def runtime_dir():
    """$XDG_RUNTIME_DIR/console-capture, or without a runtime dir a private directory in the
    user's cache, never a shared place such as /tmp where another user could plant links."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base and os.path.isabs(base):
        try:
            st = os.stat(base)
            if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid():
                return _private_dir(os.path.join(base, APP_ID))
        except OSError:
            pass
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    os.makedirs(cache, mode=0o700, exist_ok=True)
    return _private_dir(os.path.join(_private_dir(os.path.join(cache, APP_ID)), "run"))
