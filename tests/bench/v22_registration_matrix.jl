using TddESCat
const T = TddESCat
const N = T.NativeActionCategory
function check_matrix()
    result=Dict{Symbol,Int}()
    oldreads=[String[],["a"],["b"],["a","b"]]
    fresh=[String[],["a"],["new"],["bad"],["a","new"]]
    choices=([],[["a"]],[["new"]],[["bad"]],[["a"],["bad","new"]],[["a"],["owner"]],
        [["a"],["new"]],[["a","bad"],["b"]])
    for base in oldreads, drop in (true,false)
        g=T.DependencyIndex()
        T.register_consumer!(g,"owner",(;kind=:old);reads=base,proofs=["p"])
        T.track_reads!(g,"pending",["owner"])
        T.invalidate_dependents!(g,["owner","bad"])
        if drop
            T.register_consumer!(g,"owner",(;kind=:remove))
            g=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
        end
        retired=Set([base;"p"])
        for reads in fresh, proofs in fresh, routes in choices
            trial=deepcopy(g)
            live=Set(["a","b","new","p"])
            prior_inputs=Set([reads;proofs])
            intact=[p for p in routes if issubset(p,live)]
            expected=if !issubset(prior_inputs,live)
                isempty(routes) ? :isolated : :denied
            elseif !isempty(routes) && isempty(intact)
                :denied
            elseif !issubset(prior_inputs,retired) || any(p->!issubset(p,retired),intact)
                :reopened
            else
                :isolated
            end
            attempt()=T.register_consumer!(trial,"owner",(;kind=:new,proof_paths=routes);reads,proofs)
            before=trial.generation
            got=try
                attempt()
                value="owner" in trial.invalid ? :isolated : :reopened
                serial=trial.generation
                attempt()
                @assert trial.generation==serial
                value
            catch e
                e isa ArgumentError || rethrow()
                @assert trial.generation==before
                :denied
            end
            @assert "pending" in trial.invalid
            @assert got===expected (base,drop,reads,proofs,routes,got,expected)
            result[got]=get(result,got,0)+1
        end
    end
    result
end
offline=check_matrix()
online=N.with_backend(N.contract()) do
    check_matrix()
end
@assert online==offline
println(T.JSON.json((;online,offline)))
