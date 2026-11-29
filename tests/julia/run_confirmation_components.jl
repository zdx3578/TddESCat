"""Run selected confirmation component tests using the real production sources.

This loader intentionally does not initialize Catlab, Galley/Finch or the planning
backend. The selected tests exercise public observations, relation agendas,
frontier routes, response comparisons and confirmation accounting. It is not a
replacement for the full package or online game integration gate.
"""

length(ARGS) >= 3 && first(ARGS) == "--depot" || error(
    "usage: julia --project=<HTTP/JSON project> run_confirmation_components.jl --depot <directory> <test-file>...")
pushfirst!(DEPOT_PATH,abspath(ARGS[2]))

module TddESCat
    using TOML, SHA, Dates
    import HTTP, JSON
end

const ROOT = normpath(joinpath(@__DIR__,"..",".."))
const SOURCE = joinpath(ROOT,"julia","TddESCat","src")
const SKIPPED_BACKENDS = Set(["CategoryBackend.jl","GalleyAdapter.jl","PlanningAdapter.jl"])
tree = Meta.parseall(read(joinpath(SOURCE,"TddESCat.jl"),String))
container = only(filter(item->item isa Expr && item.head == :module,tree.args))
for item in last(container.args).args
    item isa Expr && item.head == :call && first(item.args) == :include || continue
    file = item.args[2]
    file in SKIPPED_BACKENDS || Base.include(TddESCat,joinpath(SOURCE,file))
end

println("Production source components loaded; external backends intentionally not loaded: ",
    join(sort!(collect(SKIPPED_BACKENDS)),", "))
for requested in ARGS[3:end]
    path = isabspath(requested) ? normpath(requested) : normpath(joinpath(ROOT,requested))
    startswith(path,joinpath(ROOT,"tests","julia") * "/") && isfile(path) ||
        throw(ArgumentError("Choose an existing tests/julia file: $requested"))
    path == abspath(@__FILE__) && throw(ArgumentError("The component loader cannot run itself"))
    # Keep each test's own constants, helpers and testsets in a fresh namespace.
    # Only the import is redirected to the source module loaded above.
    text = replace(read(path,String),r"(?m)^(using [^\n]*?)(?<!\.)\bTddESCat\b"=>s"\1Main.TddESCat")
    test_module = Module(gensym(:ConfirmationComponentTest))
    println("Running ",relpath(path,ROOT))
    Base.include_string(test_module,text,path)
end
