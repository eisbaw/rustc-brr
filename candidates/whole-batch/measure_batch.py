"""Run all shared compiler acceptance gates on the pinned GX10 host."""
import json
from resident import check, identity, require
import check_cargo
import graphs
import faults
import source


def main():
    root = check.begin("whole-batch-")
    from graph import baseline
    results = dict(worker=identity(), snapshot=baseline.snapshot(),
                   cargo_home=str(baseline.check_cargo_config(root)))
    def save(name, value):
        results[name] = value
        (root/"results.json").write_text(json.dumps(results,indent=2))
    check.unicode_source("rustc_lexer","0.1.0")
    check.unicode_source("unicode-xid","0.2.6")
    save("controls",check_cargo.activation(root))
    save("isolation",faults.exercise(root/"faults",root/"capture"))
    for name in ("pair","frozen"):
        save(name,graphs.compare(root/name,name))
    save("burst",faults.pair_burst(root/"burst",root/"pair/work"))
    save("source",source.compare(root/"source"))
    save("hir",graphs.compare(root/"hir","hir"))
    require(results["worker"] == identity(),"changed compiler during run")
    print(root/"results.json",flush=True)


if __name__ == "__main__":
    main()
