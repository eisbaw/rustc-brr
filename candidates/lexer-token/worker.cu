#include "schedule.cuh"

namespace token {
struct FirstToken {
    MIR_HD static void discover(Context w, bool all, bool missing, const Delivery &pin) {
        w.validate(pin);
        if (!w.out->error) w.discover(w.named("first_token"),all,missing);
    }
    MIR_HD static void lower(Context w, U b, U pc) {
        Select{{w,b,w.fragments[pc]}}.lowerToken(pc);
    }
    MIR_HD static void link(Context w, const Delivery &pin) { token::link(w,pin.entry); }
    MIR_HD static void encode(Context w, U b, U lane) { encodeBody(w,b,lane); }
};
using Schedule=Pipeline<FirstToken>;
} // namespace token
#ifndef LEXER_LIBRARY
int main(int argc, char **argv) { return native::run<token::Schedule>(argc,argv); }
#endif
