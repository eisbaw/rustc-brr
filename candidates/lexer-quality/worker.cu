#include "registers.cuh"
struct Entry : lexer_resolved::Profile {
    using Backend=lexer_library::Scheduled<lexer_quality::RegisterPass>;
};
#include "../lexer-library/main.cuh"
