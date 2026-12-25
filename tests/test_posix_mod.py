# Comprehensive differential test for native `posix` and stdlib `os`.

import os
import posix
import stat as statmod


def catch(fn):
    try:
        fn()
        return ("OK", None)
    except Exception as e:
        return (type(e).__name__, getattr(e, "errno", None))


def rmtree(root):
    if not os.path.lexists(root):
        return
    if os.path.islink(root) or not os.path.isdir(root):
        os.unlink(root)
        return
    for name in os.listdir(root):
        rmtree(os.path.join(root, name))
    os.rmdir(root)


class MyPath:
    def __init__(self, p):
        self.p = p

    def __fspath__(self):
        return self.p


class BadPath:
    def __fspath__(self):
        return 42


def main():
    # 1. Module basics & constants
    print("os.name:", os.name)
    print("os.sep:", os.sep, os.altsep, os.extsep, os.pathsep, os.curdir,
          os.pardir, os.devnull, repr(os.linesep))
    print("posix.error:", posix.error is OSError)
    consts = [
        "O_RDONLY", "O_WRONLY", "O_RDWR", "O_CREAT", "O_EXCL",
        "O_TRUNC", "O_APPEND", "O_NONBLOCK", "O_CLOEXEC",
        "O_DIRECTORY", "O_NOFOLLOW",
        "F_OK", "R_OK", "W_OK", "X_OK", "EX_OK",
    ]
    print("consts:", [(c, getattr(posix, c)) for c in consts])
    print("seek:", os.SEEK_SET, os.SEEK_CUR, os.SEEK_END)

    # 2. environ / environb / getenv / fsencode / fsdecode
    print("posix.environ type:", type(posix.environ).__name__)
    print("posix.environ bytes:", all(isinstance(k, bytes) and
          isinstance(v, bytes) for k, v in posix.environ.items()))
    print("PATH in os.environ:", "PATH" in os.environ,
          isinstance(os.getenv("PATH"), str))
    print("PATH in os.environb:", b"PATH" in os.environb,
          isinstance(os.getenvb(b"PATH"), bytes))
    print("missing getenv:", os.getenv("BPYTHON_NONEXISTENT_VAR_XYZ", "fb"))
    print("fsencode/decode:", os.fsencode("abc"), os.fsdecode(b"abc"))

    # 3. fspath protocol
    print("fspath str:", posix.fspath("hello"))
    print("fspath bytes:", posix.fspath(b"hello"))
    print("fspath PathLike str:", os.fspath(MyPath("abc")))
    print("fspath PathLike bytes:", os.fspath(MyPath(b"xyz")))
    print("PathLike isinstance:", isinstance(MyPath("a"), os.PathLike),
          isinstance("a", os.PathLike))
    for label, fn in [
        ("int", lambda: posix.fspath(123)),
        ("bad ret", lambda: posix.fspath(BadPath())),
    ]:
        try:
            fn()
        except TypeError as e:
            print("fspath err", label, ":", str(e))

    # 4. getcwd / getcwdb
    cwd = os.getcwd()
    cwdb = os.getcwdb()
    print("cwd types:", type(cwd).__name__, type(cwdb).__name__,
          cwd.encode("utf-8") == cwdb, os.path.isabs(cwd))

    # 5. os.path pure operations
    print("path.join:", os.path.join("a", "b", "c"),
          os.path.join("/a", "/b", "c"))
    print("path.split:", os.path.split("/a/b/c.txt"),
          os.path.splitext("/a/b/c.txt"))
    print("path.base/dir:", os.path.basename("/a/b"), os.path.dirname("/a/b"))
    print("path.norm:", os.path.normpath("/a/b/../c/./d"))

    # 6. stat_result construction and fields
    sr = os.stat_result((1, 2, 3, 4, 5, 6, 7, 8, 9, 10))
    print("stat_result:", repr(sr), len(sr), sr.n_sequence_fields,
          sr.st_mode, sr.st_size, sr[7], sr.st_atime, sr.st_mtime, sr.st_ctime,
          sr.st_atime_ns)
    sr2 = os.stat_result((1, 2, 3, 4, 5, 6, 7, 8, 9, 10),
                         {"st_mtime_ns": 9123456789})
    print("stat_result dict:", sr2.st_mtime_ns, sr2.st_atime_ns)
    try:
        sr.st_size = 99
    except AttributeError as e:
        print("stat_result readonly:", str(e))

    # 7. Process, system, random, strerror
    pid = os.getpid()
    print("pid ok:", isinstance(pid, int) and pid > 0)
    print("euid/egid:", isinstance(os.geteuid(), int) and os.geteuid() >= 0,
          isinstance(os.getegid(), int) and os.getegid() >= 0)
    print("cpu_count:", os.cpu_count())
    r0 = os.urandom(0)
    r1 = os.urandom(32)
    r2 = os.urandom(32)
    print("urandom:", len(r0), len(r1), type(r1).__name__, r1 != r2)
    print("urandom neg:", catch(lambda: os.urandom(-1)))
    print("strerror:", os.strerror(0), "|", os.strerror(2), "|",
          os.strerror(13), "|", os.strerror(22), "|", os.strerror(999))
    os.kill(pid, 0)
    print("kill self 0: ok")
    print("kill bogus:", catch(lambda: os.kill(999999999, 0)))

    # 8. Temp directory filesystem, FD, scandir, and error tests
    base = "/tmp/bpython-posix-test-%d" % pid
    rmtree(base)
    os.mkdir(base, 0o755)
    try:
        # mkdir / makedirs / rmdir / removedirs
        sub = os.path.join(base, "sub")
        os.mkdir(sub)
        print("mkdir exists/isdir:", os.path.exists(sub), os.path.isdir(sub),
              os.path.isfile(sub))
        print("mkdir dup:", catch(lambda: os.mkdir(sub)))
        nested = os.path.join(base, "a", "b", "c")
        os.makedirs(nested, exist_ok=False)
        os.makedirs(nested, exist_ok=True)
        print("makedirs ok:", os.path.isdir(nested))
        os.removedirs(nested)
        print("removedirs ok:", not os.path.exists(os.path.join(base, "a")))
        # Recreate base if removedirs stopped before base (base still has sub)
        print("base still exists:", os.path.isdir(base))

        # open / write / read / pread / pwrite / fsync / fdatasync / ftruncate
        f1 = os.path.join(base, "file1.bin")
        fd = os.open(f1, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        print("open O_EXCL dup:", catch(
            lambda: os.open(f1, os.O_WRONLY | os.O_CREAT | os.O_EXCL)))
        print("write bytes:", os.write(fd, b"hello "))
        print("write bytearray:", os.write(fd, bytearray(b"world")))
        print("write bytes2:", os.write(fd, b"!"))
        os.fsync(fd)
        os.fdatasync(fd)
        st_fd = os.fstat(fd)
        print("fstat size/reg:", st_fd.st_size, statmod.S_ISREG(st_fd.st_mode),
              type(st_fd.st_mtime).__name__, type(st_fd[8]).__name__,
              type(st_fd.st_mtime_ns).__name__)
        print("isatty file/bad:", os.isatty(fd), os.isatty(-1), os.isatty(999))
        os.close(fd)
        print("double close:", catch(lambda: os.close(fd)))

        # read + pread + pwrite (cursor preserved across pread/pwrite)
        fd = os.open(f1, os.O_RDWR)
        print("read 5:", os.read(fd, 5))
        print("pread:", os.pread(fd, 5, 6))
        print("read next 1:", os.read(fd, 1))
        print("pwrite:", os.pwrite(fd, b"WORLD", 6))
        print("read rest:", os.read(fd, 100))
        print("read eof:", os.read(fd, 10))
        print("read 0:", os.read(fd, 0))
        os.ftruncate(fd, 5)
        print("ftruncate shrink:", os.fstat(fd).st_size, os.pread(fd, 10, 0))
        os.ftruncate(fd, 8)
        print("ftruncate extend:", os.fstat(fd).st_size, os.pread(fd, 10, 0))
        print("stat by fd:", os.stat(fd).st_size, os.path.sameopenfile(fd, fd))
        os.close(fd)

        # O_APPEND
        fd = os.open(f1, os.O_WRONLY | os.O_APPEND)
        os.write(fd, b"XYZ")
        os.close(fd)
        fd = os.open(f1, os.O_RDONLY)
        print("after append:", os.read(fd, 50))
        os.close(fd)

        # truncate by path
        os.truncate(f1, 5)
        print("truncate path:", os.path.getsize(f1))

        # stat / lstat / symlink / readlink / link / samefile
        sym = os.path.join(base, "sym_file")
        os.symlink("file1.bin", sym)
        print("readlink str:", os.readlink(sym))
        print("readlink bytes:", os.readlink(sym.encode("utf-8")))
        print("islink/isfile:", os.path.islink(sym), os.path.isfile(sym))
        st_l = os.lstat(sym)
        st_f = os.stat(sym)
        st_nf = os.stat(sym, follow_symlinks=False)
        print("lstat vs stat:", statmod.S_ISLNK(st_l.st_mode),
              statmod.S_ISREG(st_f.st_mode), statmod.S_ISLNK(st_nf.st_mode),
              os.path.samefile(f1, sym))
        print("open O_NOFOLLOW sym:", catch(
            lambda: os.open(sym, os.O_RDONLY | os.O_NOFOLLOW)))
        print("realpath sym:", os.path.realpath(sym) == os.path.realpath(f1))
        print("relpath:", os.path.relpath(f1, base),
              os.path.abspath("foo") == os.path.join(cwd, "foo"))

        # Dangling symlink
        dang = os.path.join(base, "dangling")
        os.symlink("does_not_exist", dang)
        print("dangling:", os.path.lexists(dang), os.path.exists(dang),
              os.path.islink(dang), catch(lambda: os.stat(dang)))

        # Symlink to directory
        symdir = os.path.join(base, "sym_dir")
        os.symlink("sub", symdir)

        # Hard link
        hlink = os.path.join(base, "hardlink")
        os.link(f1, hlink)
        print("hardlink samefile:", os.path.samefile(f1, hlink))
        print("hardlink dup:", catch(lambda: os.link(f1, hlink)))

        # chmod / fchmod / access
        os.chmod(f1, 0o644)
        print("chmod 644:", oct(statmod.S_IMODE(os.stat(f1).st_mode)),
              os.access(f1, os.F_OK), os.access(f1, os.R_OK),
              os.access(f1, os.W_OK), os.access(f1, os.X_OK))
        os.chmod(f1, 0o755)
        print("chmod 755:", oct(statmod.S_IMODE(os.stat(f1).st_mode)),
              os.access(f1, os.X_OK))
        fd = os.open(f1, os.O_RDONLY)
        os.fchmod(fd, 0o600)
        os.close(fd)
        print("fchmod 600:", oct(statmod.S_IMODE(os.stat(f1).st_mode)))
        os.chmod(f1, 0o644)
        print("access missing:", os.access(os.path.join(base, "nope"),
              os.F_OK))

        # utime (times, ns, follow_symlinks=False, fd, errors)
        os.utime(f1, (1700000000, 1700000123))
        st_u = os.stat(f1)
        print("utime times:", int(st_u.st_mtime), st_u.st_mtime_ns)
        os.utime(f1, ns=(1700000500123456789, 1700000600987654321))
        st_u2 = os.stat(f1)
        print("utime ns:", st_u2.st_mtime_ns)
        os.utime(dang, ns=(1700000000000000000, 1700000000000000000),
                 follow_symlinks=False)
        print("utime nofollow:", os.lstat(dang).st_mtime_ns)
        fd = os.open(f1, os.O_RDONLY)
        os.utime(fd, (1700000200, 1700000300))
        os.close(fd)
        print("utime fd:", int(os.stat(f1).st_mtime))
        os.utime(f1, None)
        print("utime now:", os.stat(f1).st_mtime > 1700000300)
        print("utime both:", catch(lambda: os.utime(f1, (1, 2), ns=(1, 2))))
        print("utime bad:", catch(lambda: os.utime(f1, (1,))),
              catch(lambda: os.utime(f1, ns=(1,))))

        # listdir (str, bytes, PathLike, default)
        names_s = sorted(os.listdir(base))
        names_b = sorted(os.listdir(base.encode("utf-8")))
        names_p = sorted(os.listdir(MyPath(base)))
        print("listdir str:", names_s)
        print("listdir bytes match:", names_b == [n.encode() for n in names_s])
        print("listdir PathLike match:", names_p == names_s)
        print("listdir default:", "test_posix_mod.py" in os.listdir(),
              "test_posix_mod.py" in os.listdir(None))

        # scandir + DirEntry (including default path and stat caching)
        with os.scandir() as it_def:
            def_items = [e.name for e in it_def]
        print("scandir default has test file:",
              "test_posix_mod.py" in def_items)
        entries = {}
        with os.scandir(base) as it:
            for e in it:
                s1 = e.stat(follow_symlinks=False)
                s2 = e.stat(follow_symlinks=False)
                entries[e.name] = (
                    repr(e),
                    os.fspath(e) == os.path.join(base, e.name),
                    e.path == os.path.join(base, e.name),
                    e.is_dir(),
                    e.is_dir(follow_symlinks=False),
                    e.is_file(),
                    e.is_file(follow_symlinks=False),
                    e.is_symlink(),
                    e.is_junction(),
                    e.inode() == os.lstat(e.path).st_ino,
                    s1 is s2,
                )
        for k in sorted(entries):
            print("scandir", k, ":", entries[k])

        # scandir bytes & close
        it = os.scandir(base.encode("utf-8"))
        first = next(it)
        print("scandir bytes:", isinstance(first.name, bytes),
              isinstance(first.path, bytes))
        it.close()
        print("scandir after close:", list(it))

        # rename / replace / unlink / remove
        f2 = os.path.join(base, "file2.bin")
        os.rename(hlink, f2)
        print("rename:", not os.path.exists(hlink), os.path.exists(f2))
        f3 = os.path.join(base, "file3.bin")
        fd = os.open(f3, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        os.write(fd, b"new")
        os.close(fd)
        os.replace(f3, f2)
        print("replace:", not os.path.exists(f3), os.path.getsize(f2))
        os.remove(f2)
        print("remove:", not os.path.exists(f2))

        # Error mappings & filename attributes
        print("err unlink dir:", catch(lambda: os.unlink(sub)))
        print("err rmdir file:", catch(lambda: os.rmdir(f1)))
        print("err rmdir nonempty:", catch(lambda: os.rmdir(base)))
        print("err listdir file:", catch(lambda: os.listdir(f1)))
        print("err open O_DIR file:", catch(
            lambda: os.open(f1, os.O_RDONLY | os.O_DIRECTORY)))
        print("err open missing:", catch(
            lambda: os.open(os.path.join(base, "missing"), os.O_RDONLY)))
        print("err read badfd:", catch(lambda: os.read(999, 1)),
              catch(lambda: os.read(999, 0)))
        print("err write badfd:", catch(lambda: os.write(999, b"x")))
        print("err fstat badfd:", catch(lambda: os.fstat(999)))
        print("err ftruncate badfd:", catch(lambda: os.ftruncate(999, 0)))
        print("err read neg:", catch(lambda: os.read(0, -1)))
        print("err ftruncate neg:", catch(lambda: os.ftruncate(0, -1)))
        print("err nul str:", catch(lambda: os.stat("a\x00b")))
        print("err nul bytes:", catch(lambda: os.stat(b"a\x00b")))
        try:
            os.stat(os.path.join(base, "missing_x"))
        except FileNotFoundError as e:
            print("err attr:", e.errno, e.filename.endswith("missing_x"))
        try:
            os.rename(os.path.join(base, "no_src"),
                      os.path.join(base, "no_dst"))
        except FileNotFoundError as e:
            print("err attr2:", e.errno, e.filename.endswith("no_src"),
                  e.filename2.endswith("no_dst"))
    finally:
        rmtree(base)
    print("cleaned:", not os.path.exists(base))


main()
