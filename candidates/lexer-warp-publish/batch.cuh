// Compare the entire returned envelope after stopping each sample clock.
// The harness separately compares the final object against the CPU output.
struct PublicationBatch {
    std::vector<unsigned char> first;
    U verified = 0;
    void observe(const Output &out) {
        check(!out.error && out.size && out.size <= TextBytes, "failed publication in batch");
        auto bytes = reinterpret_cast<const unsigned char *>(&out);
        if (!verified)
            first.assign(bytes, bytes + sizeof(out));
        else
            check(std::memcmp(first.data(), bytes, sizeof(out)) == 0, "publication changed in batch");
        ++verified;
    }
};
