# Historical two-argument entry now delegates to the ordinary native supervisor.
include(joinpath(@__DIR__, "..", "run.jl"))

length(ARGS) == 2 || error("Expected a frozen run configuration and public directory")
exit(main(["--config", ARGS[1], "--public-dir", ARGS[2]]))
