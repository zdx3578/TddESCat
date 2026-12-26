# Standalone read-only comparisons use the production transport and pinned
# installation. No sidecar file can select or start a learner in production.
import TOML
function with_test_kernel(f,path)
    settings=TOML.parsefile(path)
    if haskey(settings,"runtime")
        spec=settings["runtime"]
        resolve(p)=abspath(dirname(path),p)
        # The isolated V21 comparison archive records these loaded versions.
        return Effects.with_action_kernel(f,resolve(spec["gap"]),join(resolve.(spec["gap_roots"]),';'),
            ["4.16.1","2026.12-25","2026.12-05"])
    end
    names=("gap","cap","finsets_for_cap")
    versions=String[settings["versions"][k] for k in names]
    Effects.with_action_kernel(f,settings["executable"],join(settings["package_roots"],';'),versions)
end
