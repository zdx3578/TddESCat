using TOML
using Pkg

length(ARGS) == 2 && ARGS[1] == "--config" || error("usage: preflight_julia.jl --config <path>")
runtime = TOML.parsefile(ARGS[2])
VERSION == VersionNumber(runtime["julia"]["version"]) || error("Unexpected Julia version: $VERSION")
realpath(Base.active_project()) == realpath(joinpath(@__DIR__,"..","julia","TddESCat","Project.toml")) ||
    error("Expected julia/TddESCat as active project")
runtime["julia_cache"]["depot"] in DEPOT_PATH || error("Configured Julia depot is absent")
using TddESCat
import HTTP
import JSON
Pkg.status(;mode=Pkg.PKGMODE_MANIFEST)
