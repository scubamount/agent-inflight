#define _DEFAULT_SOURCE
#define _DARWIN_C_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <fnmatch.h>
#include <limits.h>
#include <regex.h>
#include <sqlite3.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#ifdef __APPLE__
#include <libproc.h>
#endif

// Return one ancestor's process name and parent, without reading command
// arguments.
int inflight_parent(int pid, char *out, size_t cap) {
  if (pid == 0)
    pid = getppid();
  if (pid <= 1 || cap < 64)
    return 0;
  int parent = 0;
#ifdef __APPLE__
  struct proc_bsdinfo info;
  if (proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, &info, sizeof(info)) !=
      sizeof(info))
    return 0;
  parent = info.pbi_ppid;
  snprintf(out, cap, "%d %s", pid, info.pbi_name);
#else
  char name[64], comm[64];
  snprintf(name, sizeof(name), "/proc/%d/stat", pid);
  FILE *file = fopen(name, "r");
  if (!file)
    return 0;
  int fields = fscanf(file, "%*d (%63[^)]) %*c %d", comm, &parent);
  fclose(file);
  if (fields != 2)
    return 0;
  snprintf(out, cap, "%d %s", pid, comm);
#endif
  return parent;
}

int inflight_glob(const char *pattern, size_t n, const char *name, size_t m,
                  int repo) {
  char *p = strndup(pattern, n), *s = strndup(name, m);
  int flags = FNM_NOESCAPE;
#ifdef __APPLE__
  if (repo)
    flags |= FNM_CASEFOLD;
#else
  (void)repo;
#endif
  int found = p && s && fnmatch(p, s, flags) == 0;
  free(p);
  free(s);
  return found;
}

static int path(char *dst, const char *src, size_t n, const char *suffix) {
  if (n == 0 || n >= PATH_MAX - strlen(suffix) || memchr(src, 0, n))
    return 0;
  memcpy(dst, src, n);
  strcpy(dst + n, suffix);
  return 1;
}

int inflight_lock(const char *p, size_t n, int attempts) {
  char name[PATH_MAX];
  if (!path(name, p, n, ".lock"))
    return -1;
  int fd =
      open(name, O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK, 0600);
  struct stat st;
  if (fd < 0)
    return -1;
  if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_nlink == 1 &&
      !fchmod(fd, 0600)) {
    do {
      if (!flock(fd, LOCK_EX | LOCK_NB))
        return fd;
      if (errno != EWOULDBLOCK && errno != EAGAIN)
        break;
      if (--attempts <= 0) {
        close(fd);
        return -2; /* Only a contended lock is worth retrying. */
      }
      usleep(20000);
    } while (1);
  }
  close(fd);
  return -1;
}
void inflight_unlock(int fd) { close(fd); }

uint64_t inflight_stamp(const char *p, size_t n) {
  char name[PATH_MAX];
  struct stat st;
  if (!path(name, p, n, ""))
    return UINT64_MAX;
  if (lstat(name, &st))
    return errno == ENOENT ? 0 : UINT64_MAX;
  if (!S_ISREG(st.st_mode))
    return UINT64_MAX;
#ifdef __APPLE__
  struct timespec ts = st.st_mtimespec;
#else
  struct timespec ts = st.st_mtim;
#endif
  uint64_t t = (uint64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
  return ((t ^ (st.st_ino * UINT64_C(1099511628211)) ^
           (st.st_size * UINT64_C(1469598103934665603))) >>
          1) +
         1;
}
int inflight_private(const char *p, size_t n) {
  char name[PATH_MAX];
  struct stat st;
  return path(name, p, n, "") && !lstat(name, &st) && S_ISREG(st.st_mode) &&
         !(st.st_mode & 077);
}
int inflight_directory(const char *p, size_t n) {
  char name[PATH_MAX];
  if (!path(name, p, n, ""))
    return 0;
  if (mkdir(name, 0700) && errno != EEXIST)
    return 0;
  int fd = open(name, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
  if (fd < 0)
    return 0;
  int ok = !fchmod(fd, 0700);
  close(fd);
  return ok;
}
static int put(int fd, const char *s, size_t len) {
  while (len) {
    ssize_t w = write(fd, s, len);
    if (w < 0 && errno == EINTR)
      continue;
    if (w <= 0)
      return 0;
    s += w;
    len -= w;
  }
  return 1;
}
int inflight_save(const char *p, size_t n, const char *s, size_t len,
                  uint64_t expected) {
  char name[PATH_MAX], tmp[PATH_MAX];
  if (!path(name, p, n, "") || !path(tmp, p, n, ".XXXXXX") ||
      expected == UINT64_MAX)
    return 2;
  int fd = mkstemp(tmp);
  if (fd < 0)
    return 2;
  int ok = !fchmod(fd, 0600) && put(fd, s, len) && !fsync(fd);
  int result = 2;
  if (!close(fd) && ok) {
    if (expected != inflight_stamp(p, n))
      result = 3;
    else if (!expected)
      result = link(tmp, name) ? (errno == EEXIST ? 3 : 2) : 0;
    else if (!rename(tmp, name))
      return 0;
  }
  unlink(tmp);
  return result;
}
int inflight_append(const char *p, size_t n, const char *s, size_t len) {
  char name[PATH_MAX];
  if (!path(name, p, n, ""))
    return 0;
  int fd = open(
      name, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK,
      0600);
  if (fd < 0)
    return 0;
  struct stat st;
  int ok = !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_nlink == 1 &&
           !fchmod(fd, 0600) && put(fd, s, len);
  close(fd);
  return ok;
}
int inflight_real(const char *p, size_t n, char *out, size_t cap) {
  char name[PATH_MAX], dst[PATH_MAX];
  if (!path(name, p, n, "") || !realpath(name, dst) || strlen(dst) >= cap)
    return 0;
#ifdef __APPLE__
  int fd = open(dst, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
  if (fd >= 0) {
    if (fcntl(fd, F_GETPATH, name) == 0 && strlen(name) < cap)
      strcpy(dst, name);
    close(fd);
  }
#endif
  memcpy(out, dst, strlen(dst));
  return (int)strlen(dst);
}
double inflight_now(void) {
  struct timespec ts;
  clock_gettime(CLOCK_REALTIME, &ts);
  return ts.tv_sec + ts.tv_nsec / 1e9;
}
int inflight_date(double ts, char *out, size_t cap) {
  if (!(ts >= 0 && ts < 253402300800.0))
    return 0;
  time_t t = (time_t)ts;
  struct tm tm;
  if (!localtime_r(&t, &tm))
    return 0;
  return (int)strftime(out, cap, "%Y-%m-%d %H:%M:%S", &tm);
}
int inflight_random(void) {
  unsigned char id[3];
  int fd = open("/dev/urandom", O_RDONLY | O_CLOEXEC);
  if (fd < 0)
    return -1;
  ssize_t r = read(fd, id, 3);
  close(fd);
  return r == 3 ? (id[0] << 16 | id[1] << 8 | id[2]) : -1;
}
// Patterns come from the application, never from journal text.
int inflight_matches(const char *text, size_t n, const char *pattern,
                     size_t m) {
  char *s = strndup(text, n), *r = strndup(pattern, m);
  regex_t rx;
  int result = -1;
  if (s && r && !regcomp(&rx, r, REG_EXTENDED | REG_NOSUB)) {
    result = !regexec(&rx, s, 0, NULL, 0);
    regfree(&rx);
  }
  free(s);
  free(r);
  return result;
}

// Read one bound, read-only SQLite query. A negative size reports a short
// buffer.
int inflight_query(const char *p, size_t n, const char *sql, size_t m,
                   const char *id, size_t k, char *out, size_t cap) {
  char name[PATH_MAX];
  sqlite3 *db = NULL;
  sqlite3_stmt *stmt = NULL;
  int result = 0;
  if (!path(name, p, n, "") || m > INT_MAX || k > INT_MAX)
    return 0;
  if (sqlite3_open_v2(name, &db, SQLITE_OPEN_READONLY | SQLITE_OPEN_NOMUTEX,
                      NULL) != SQLITE_OK)
    goto done;
  sqlite3_db_config(db, SQLITE_DBCONFIG_TRUSTED_SCHEMA, 0, NULL);
  if (sqlite3_prepare_v2(db, sql, (int)m, &stmt, NULL) != SQLITE_OK ||
      !sqlite3_stmt_readonly(stmt))
    goto done;
  if (sqlite3_bind_text(stmt, 1, id, (int)k, SQLITE_STATIC) != SQLITE_OK)
    goto done;
  if (sqlite3_step(stmt) == SQLITE_ROW) {
    const unsigned char *s = sqlite3_column_text(stmt, 0);
    int size = sqlite3_column_bytes(stmt, 0);
    if (s && size > 0) {
      result = (size_t)size > cap ? -size : size;
      if (result > 0)
        memcpy(out, s, size);
    }
  }
done:
  sqlite3_finalize(stmt);
  sqlite3_close(db);
  return result;
}
