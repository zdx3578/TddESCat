# Public closure is an independent premise. A withdrawal or a truncation
# can leave proved keys but removes permission to return an exact number.
using TddESCat
const T=TddESCat
include("layers.jl")

const COUNT_PROGRAM=only(T.synthesize_effect_fold(
    [(blocks=[[9],[9]],answer=1),(blocks=[[8],[9]],answer=2)]).answers)

function check_layer(rows,deliver)
    # Log visits in the order used by the list-style decomposition. The
    # reverse reduction includes its explicit terminal node.
    expanded=String[]
    events=String[]
    for key in rows
        push!(expanded,key)
        push!(events,"U"*key)
    end
    push!(expanded,".")
    push!(events,"U.")
    function lift(x)
        push!(events,"F"*x)
        return x in (".","-") ? Set{String}() : Set([x])
    end
    keys=T.run_effect_fold(expanded,lift,union;cut="head")
    members=filter(!=("-"),rows)
    if !isempty(members)
        for cut in ("head","half")
            @assert T.interpret_effect_fold(COUNT_PROGRAM,members;cut)==length(keys)
        end
    end
    deliver("solver",keys,events)
end

each_layer(check_layer,ARGS)

# Replay version changes independently of the expansion result. The
# truncated input has a separate ledger, so it cannot authorize a delivery
# to the corresponding complete input.
function replay_versions(output,contexts)
    dim=T.DimensionDefinition(:read_keys,:range,"confirmed-paths";uses=(:verify,))
    op=T.ComputationOperation(dim,(:name,),:row)
    owner=T.computation_instance("check",op)
    call=T.computation_site(op,("read_keys",);reads=("paths",))
    code=T.lower_computation_requests((call,),(),(owner,);phase=:before,purpose=:verify,allowed=("paths",))
    ledgers=Dict{String,NamedTuple}()
    invalid=0
    delivered=0
    for (line,c) in zip(eachline(output),contexts)
        _,_,_,keys,_=split(line,'|')
        payload=isempty(keys) ? () : Tuple(String.(split(keys,',')))
        request=c["request"]
        v=1+c["version"]
        world=T.computation_context(Tuple(c["scope"]),c["cutoff"],request,("paths",);version=v)
        previous=get(ledgers,request,nothing)
        if v>1
            @assert previous.version==v-1
            old=T.resume_computation!(previous.account,code,previous.ticket,world,"check",previous.payload)
            @assert old.status==:invalidated
            invalid+=1
        end
        account=T.ComputationClaims()
        ticket=T.begin_computation!(account,code,world)
        step=T.resume_computation!(account,code,ticket,world,"check",payload)
        @assert step.status==:delivered && only(step.step.answers)==payload
        @assert T.resume_computation!(account,code,ticket,world,"check",payload).status==:already_delivered
        # A second version-one record is the independently truncated check.
        if v>1 || isnothing(previous)
            ledgers[request]=(;version=v,account,ticket,payload)
        end
        delivered+=1
    end
    @assert delivered==length(contexts) && invalid==7*length(ledgers)
    println((;delivered,invalid))
end

replay_versions(ARGS[2],T.read_json(joinpath(dirname(ARGS[1]),"contexts.json")))
