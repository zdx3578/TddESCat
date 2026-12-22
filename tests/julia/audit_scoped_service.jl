# Compare the two independent readers of original, sealed contracts. This
# reads no world state after the command and does not launch a transport.
using Test, TddESCat
const T=TddESCat

function original_contract(c)
    fields=Dict{Symbol,Any}(:question=>c["question"],:queries=>c["queries"],:source=>Symbol(c["source"]))
    for key in ("projected_distinction","construction_probe","repair_probe","role_binding_probe",
                "residual_omission_probe","spatial_probe")
        haskey(c,key) && (fields[Symbol(key)]=c[key])
    end
    if haskey(c,"control_use")
        u=c["control_use"]
        fields[:control_use]=(;scope=u["scope"],grant=u["grant"],ports=[(query=p["query"],) for p in u["ports"]])
    end
    return (;fields...)
end

function original_services(path)
    report=T.read_json(path)
    store=T.RunStore(report["public"])
    for r in report["rows"]
        event=T.read_json(T.store_path(store,"events",r["event"]*".json"))
        file=T.store_path(store,"decisions",event["command_ref"]*".json")
        @test T.content_hash_file(file)==r["seal"]["decision_sha256"]==event["dispatch"]["decision_sha256"]
        decision=T.resolve_effect_question_lists(T.read_json(file)) do _,digest,count
            bytes=T.read_blob(store,digest)
            T.checked_effect_question_list_size(length(bytes),count)
            [bytes2hex(@view(bytes[i:i+31])) for i in 1:32:length(bytes)]
        end
        @test decision["action"]==r["action"] && decision["before_ref"]==r["before"]
        contracts=original_contract.(decision["question_contracts"])
        adopted=[(question=p["question"],kind=Symbol(p["kind"])) for p in decision["adopted_proofs"] if p["kind"]=="effect"]
        actual=T.scoped_services(contracts,adopted)
        @test T.parse_json(T.JSON.json(actual))==r["services"]
        @test T.scoped_services(reverse(contracts),reverse(adopted))==actual
        path=T.store_path(store,"checks",event["command_ref"]*".json")
        @test T.content_hash_file(path)==r["check"] && T.scoped_event_root(event)==r["root"]
        check=T.read_json(path)
        answers=[(question=q["question"],status=Symbol(q["status"]),event=q["event"],queries=q["queries"])
            for q in check["question_settlement"]["questions"]]
        controls=Dict(c["question"]=>(scope=c["scope"],event=c["event"],status=Symbol(c["status"]),
            scope_conflict=c["scope_conflict"],source_outside=c["source_outside"],grant=c["grant"],
            participation=Symbol(c["participation"])) for c in get(check,"control_qualifications",()))
        components=[(question=c["question"],event=c["event"],scope=c["scope"],
            continuation_status=Symbol(c["continuation_status"])) for c in get(check,"control_components",())]
        results=T.scoped_service_results(actual,answers,controls,components)
        @test T.parse_json(T.JSON.json(results))==r["results"]
        @test T.scoped_service_results(actual,reverse(answers),controls,reverse(components))==results
    end
end

isempty(ARGS) && error("Pass one or more original tests.bench.v21_scoped_prefix reports")
@testset "真实合约逐服务重建和换序" begin
    foreach(original_services,ARGS)
end
