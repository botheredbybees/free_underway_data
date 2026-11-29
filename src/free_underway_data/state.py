import contextlib
import errno
import fcntl
import json
import os


def load_state(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(path, state):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w') as f:
            json.dump(state, f, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


@contextlib.contextmanager
def state_lock(path):
    """Hold an exclusive lock on <path>.lock for the block. Yields False, without waiting, if another run holds it.

    Two runs sharing a state file would each save their own view of it and lose the other's update. If the lock file cannot be
    made (a read-only folder), or the filesystem cannot lock, the run goes ahead without a lock (the second case with a warning)."""
    lock_path = path + '.lock'
    try:
        os.makedirs(os.path.dirname(os.path.abspath(lock_path)), exist_ok=True)
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
    except OSError:
        yield True
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:           # another run holds the lock
            yield False
            return
        except OSError as e:
            if e.errno == errno.EACCES:   # a CIFS (Windows file share) mount answers "Permission denied" when another run holds the lock;
                yield False               # the lock file itself was opened for writing just above, so this cannot be a permissions problem
                return
            # this filesystem cannot lock (a network mount without a lock daemon): go ahead without
            print(f"warning: could not lock {lock_path} ({e.strerror or e}); runs that overlap could repeat Argo rows")
        yield True
    finally:
        os.close(fd)                      # closing the file releases the lock
