/* Linked into every libharness.a (compiled without coverage instrumentation).
 *
 * - fredbear_harness_init(): libFuzzer calls LLVMFuzzerInitialize once before the first input when
 *   the harness defines it (libxml2's does: allocator hooks, parser init). fredbear calls this.
 * - LLVMFuzzerMutate(): libxml2's harness also defines a custom mutator that calls libFuzzer's
 *   LLVMFuzzerMutate. fredbear never calls the custom mutator (it uses its own operator
 *   families), but the symbol must exist to link. This stub leaves the input unchanged.
 * - fredbear_run() (fredbear --recover): runs one input and recovers from a hang or a crash in the
 *   same process, so the campaign and the scheduler's state go on. A CPU-time timer (user plus
 *   system time, ITIMER_PROF / SIGPROF, which LibAFL does not use) bounds the run; SIGSEGV/SIGABRT/SIGBUS/SIGFPE/SIGILL are caught on an
 *   alternate stack. Either way the handler siglongjmps out of the harness. Whatever the
 *   interrupted call had allocated is leaked, and library state it left half-updated stays so;
 *   both are bounded by the (rare) number of hangs and crashes.
 *   A C++ harness that throws (std::bad_alloc under the memory limit) would abort the process,
 *   since the exception cannot unwind through Rust: C++ targets link cxx_guard.cc (and compile this
 *   file with -DFREDBEAR_CXX_GUARD), which defines
 *   fredbear_guarded_call() (try/catch around the harness), and fredbear_run() returns 3 then.
 * - fredbear_set_mem_limit(): caps the process's address space (RLIMIT_AS), so a huge allocation
 *   fails (malloc returns NULL, which the library handles) instead of thrashing, as libFuzzer's
 *   -malloc_limit_mb / -rss_limit_mb do (OSS-Fuzz: 2560 MB). */
#include <setjmp.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/time.h>

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size);

int LLVMFuzzerInitialize(int *argc, char ***argv) __attribute__((weak));

/* cxx_guard.cc (C++ targets only): 0 normally, 1 if the harness threw. A weak reference would not
 * pull cxx_guard.o out of libharness.a, so C++ targets compile this file with -DFREDBEAR_CXX_GUARD. */
#ifdef FREDBEAR_CXX_GUARD
int fredbear_guarded_call(const uint8_t *data, size_t size);
#else
int fredbear_guarded_call(const uint8_t *data, size_t size) __attribute__((weak));
#endif

void fredbear_harness_init(void) {
    static char name[] = "fredbear";
    static char *args[] = {name, NULL};
    static int argc = 1;
    static char **argv = args;
    if (LLVMFuzzerInitialize) {
        LLVMFuzzerInitialize(&argc, &argv);
    }
}

__attribute__((weak)) size_t LLVMFuzzerMutate(uint8_t *data, size_t size, size_t max_size) {
    (void) data;
    (void) max_size;
    return size;
}

static sigjmp_buf run_env;
static volatile sig_atomic_t in_run;
static const int crash_signals[] = {SIGSEGV, SIGABRT, SIGBUS, SIGFPE, SIGILL};

static void on_signal(int sig) {
    if (!in_run) {
        /* Not inside the harness: restore the default action and re-raise. */
        signal(sig, SIG_DFL);
        raise(sig);
        return;
    }
    in_run = 0;
    siglongjmp(run_env, sig == SIGPROF ? 1 : 2);
}

static void install(void) {
    static int done;
    if (done) {
        return;
    }
    done = 1;
    stack_t ss;
    ss.ss_size = 1 << 16;
    ss.ss_sp = malloc(ss.ss_size);
    ss.ss_flags = 0;
    sigaltstack(&ss, NULL);
}

/* 0: ok, 1: timeout (more than timeout_ms of CPU time), 2: crash, 3: C++ exception. */
int fredbear_run(const uint8_t *data, size_t size, unsigned timeout_ms) {
    install();
    /* Re-installed every run: LibAFL installs its own crash handlers when the executor is built. */
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_signal;
    sa.sa_flags = SA_ONSTACK;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGPROF, &sa, NULL);
    for (size_t i = 0; i < sizeof crash_signals / sizeof crash_signals[0]; i++) {
        sigaction(crash_signals[i], &sa, NULL);
    }
    struct itimerval on = {{0, 0}, {timeout_ms / 1000, (timeout_ms % 1000) * 1000}};
    struct itimerval off = {{0, 0}, {0, 0}};
    int code = sigsetjmp(run_env, 1);
    if (code == 0) {
        in_run = 1;
        setitimer(ITIMER_PROF, &on, NULL);
#ifdef FREDBEAR_CXX_GUARD
        if (fredbear_guarded_call(data, size)) code = 3;
#else
        if (fredbear_guarded_call) {
            if (fredbear_guarded_call(data, size)) code = 3;
        } else {
            LLVMFuzzerTestOneInput(data, size);
        }
#endif
        in_run = 0;
    }
    setitimer(ITIMER_PROF, &off, NULL);
    return code;
}

int fredbear_set_mem_limit(unsigned long mb) {
    struct rlimit rl = {mb << 20, mb << 20};
    return setrlimit(RLIMIT_AS, &rl);
}
