# Freeze two real sequence corpora for the native Rust/supervisor restart audit.
include("v14_recorded_click_programs.jl")

function freeze_recorded_retries(binary, destination, paths)
    repo = normpath(joinpath(@__DIR__,"../.."))
    catalog = T.read_json(joinpath(repo,"config/official-public25-sources.json"))
    ceiling = 31
    prefixes = [last(confirmed_prefix(path,ceiling,catalog;through_sequence=ceiling)) for path in paths]
    guids = [first(entries).observation.guid for entries in prefixes]
    length(guids) >= 2 && allunique(guids) || error("Distinct original sessions are required")
    observations = Dict{String,T.PublicEffects}()
    T.replay_effects!(observations,prefixes)
    stamps = T.parse_json(read(Cmd([binary,"--identity"]),String))
    mkdir(destination)
    queue = mkpath(joinpath(destination,"learning"))
    previous = nothing
    jobs = []
    for (index,starts) in enumerate(((3,),(3,30)))
        windows = [filter(r->n-1<=r.event["sequence"]<=n+1,entries) for n in starts for entries in prefixes]
        @assert all(w->length(w)==3 && w[2].event["before_ref"]==w[1].event["event_id"] &&
            w[3].event["before_ref"]==w[2].event["event_id"],windows)
        corpus = T.compile_sequence_corpus(windows;observations)
        refs = sort!(unique!([id for scope in corpus.scopes for id in scope["events"]]))
        @assert !isempty(refs) && issubset(refs,[r.event["event_id"] for window in windows for r in window[2:3]])
        name = "job-" * lpad(index,6,'0')
        job = joinpath(queue,name)
        T.freeze_stitch_job(joinpath(job,"input"),name,"sequence-" * T.program_corpus_key(corpus),
            T.LibrarySnapshot(),corpus.signature,corpus.programs,corpus.origins,corpus.slots;
            repo_root=repo,config_path=joinpath(repo,"config/stitch.toml"),engine_identity=stamps,
            intent="program",consumer="program-semantics",obligation_refs=refs,predecessor_job=previous,
            input_scope_complete=isempty(corpus.obligations))
        push!(jobs,(job=name,programs=length(corpus.programs),refs))
        previous = job
    end
    @assert issubset(jobs[1].refs,jobs[2].refs) && !isempty(setdiff(jobs[2].refs,jobs[1].refs))
    T.atomic_json(joinpath(destination,"recorded-sources.json"),(;paths,guids,jobs,engine=stamps))
end

if abspath(PROGRAM_FILE) == @__FILE__
    length(ARGS)>=4 || error("BINARY NEW_DIRECTORY ORIGINAL_PUBLIC ORIGINAL_PUBLIC ...")
    freeze_recorded_retries(abspath(ARGS[1]),abspath(ARGS[2]),abspath.(ARGS[3:end]))
end
