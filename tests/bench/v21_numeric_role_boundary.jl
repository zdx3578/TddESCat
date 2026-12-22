# Read-only inspection of sealed pre-dispatch checkpoints. A legacy mixed
# scalar language can be re-derived for comparison without editing the
# checkpoint, its sources, or the role vocabulary used for relation tasks.
include("v21_program_rankings.jl")

function inspect_numeric_frontier!(frontier,language,rebuild)
    T=TddESCat
    names=sort!([name for (name,role) in frontier.role_language if !T.numeric_role_definition(name,role)])
    isempty(names) && return nothing
    all(startswith(name,"partition-role/") && haskey(language,name) &&
        T.role_signature(language[name])==T.role_signature(frontier.role_language[name]) for name in names) ||
        error("Unidentified scalar input")
    uses=count(keys(frontier.claims)) do (term,guard)
        !isdisjoint(term.ports,names) || !isdisjoint(first.(guard),names)
    end
    report=(;names,rows=length(frontier.order),claims=length(frontier.claims),uses,cursor=string(frontier.cursor))
    rebuild || return report
    f=T.ScalarFrontier()
    # Use only original, eligible columns. A definition published after a
    # training row cannot silently be added to that row.
    merge!(f.role_language,T.additional_numeric_roles(f.role_language,frontier.role_language;deduplicate=false))
    for event in frontier.order
        r=frontier.rows[event]
        state=deepcopy(r.state)
        for name in names
            delete!(state.features,name)
            delete!(state.slots,name)
        end
        T.observe_numeric!(f,event,r.before,r.after,state;capacity=r.capacity,reads=r.reads,
            phase=r.phase,guard_input=get(r,:guard_input,nothing))
    end
    T.advance_numeric!(f,Int(frontier.cursor))
    f.order==frontier.order && f.cursor==frontier.cursor &&
        all(isdisjoint(term.ports,names) && isdisjoint(first.(guard),names) for (term,guard) in keys(f.claims)) ||
        error("Event, construction work or scalar input changed")
    # Only the in-memory copy restored by frozen_offer. No store writes.
    for field in fieldnames(T.ScalarFrontier)
        setfield!(frontier,field,getfield(f,field))
    end
    return merge(report,(;refitted_claims=length(f.claims)))
end

function check_numeric_roles(public_dir,digest,mode)
    mode in ("original","refit","clean") || error("Expected original, refit or clean")
    h=frozen_offer(public_dir,digest)
    mktempdir() do dir
        training=haskey(h.release,"construction") ? pinned_training(public_dir,h,dir) : nothing
        T.with_session_learning(h.session,false) do
            i=scoring_inputs(h,training)
            k=i.knowledge
            mixed=NamedTuple[]
            nums=IdDict()
            vocabulary=deepcopy(k.role_language)
            for x in Iterators.flatten((values(k.active),values(k.observed_conditions))),m in x.rule.effects
                f=m.numeric
                (isnothing(f) || haskey(nums,f)) && continue
                nums[f]=true
                report=inspect_numeric_frontier!(f,k.role_language,mode=="refit")
                isnothing(report) || push!(mixed,(;x.rule.id,m.family,report...))
            end
            vocabulary==k.role_language || error("Shared evidence was modified")
            partition=count(n->startswith(n,"partition-role/"),keys(k.role_language))
            println(T.JSON.json((;digest,mode,seq=h.entry.event["sequence"],total=length(nums),mixed,
                role_count=length(k.role_language),partition)))
            flush(stdout)
            mode=="clean" && !isempty(mixed) && error("Partition reused as whole-component count")
            rank=@timed T.ranked_public_actions(i.knowledge,i.obs,i.history,Dict{T.ConcreteAction,Int}(),i.coordinates;
                i.evidence...,state_history=i.live,meters=i.meters,guard_source=i.guard,regions=i.knowledge.receipt,
                programs_pending=true)
            vocabulary==k.role_language || error("Role vocabulary changed in ranking")
            println(T.JSON.json((;action=first(rank.value.ranked).action,rows=length(rank.value.ranked),
                rank.time,rank.bytes)))
        end
    end
end

abspath(PROGRAM_FILE)==(@__FILE__) && check_numeric_roles(ARGS...)
