// Linked into the libharness.a of C++ targets (libtiff) next to harness_shim.c: calls the harness
// inside try/catch, so an exception (std::bad_alloc when --mem-limit-mb makes `new` fail) is
// reported to fredbear --recover as an out-of-memory input instead of aborting the process (a C++
// exception cannot unwind through the Rust frames above the harness).
#include <cstddef>
#include <cstdint>

extern "C" int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size);

extern "C" int fredbear_guarded_call(const uint8_t *data, size_t size) {
    try {
        LLVMFuzzerTestOneInput(data, size);
        return 0;
    } catch (...) {
        return 1;
    }
}
