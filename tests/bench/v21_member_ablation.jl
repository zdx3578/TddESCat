# Freeze a disproof and its prior positives. Challenge the re-created reader
# without querying the response or making any further public command.
include("v21_member_prefix.jl")

function challenge_members(public,limit)
    cases=NamedTuple[]
    function challenge(index,known,obs,before,action,full)
        function repeat(ix=index;omit=())
            T.member_forecast(ix,known,obs,before,action;revise=true,omit)
        end
        for study in full.reopenings
            name=study.definition
            function project(f)
                isnothing(f) && return (;status="absent",uses=String[])
                i=findfirst(s->s.definition==name,get(f,:reopenings,()))
                status=isnothing(i) ? "no_condition" : f.reopenings[i].status
                uses=[r.reader for r in f.readings if any(p->p.definition==name,r.proofs)]
                return (;status,uses)
            end
            function remove(id)
                copy=deepcopy(index)
                T.invalidate_dependents!(copy,[id])
                return project(repeat(copy))
            end
            columns=[(;c.ink,result=project(repeat(;omit=[c.ink]))) for c in study.columns]
            joint=project(repeat(;omit=[c.ink for c in study.columns]))
            isempty(joint.uses) || error("Reader reused an unqualified retired definition")
            proofs=[(;p.id,result=remove(p.id)) for p in [study.sources;study.failures]]
            restored=repeat()
            restored==full || error("Removal affected the sealed reader")
            push!(cases,(;before,action,study,original=project(full),columns,joint,proofs,
                restored=project(restored),inputs=T.member_reads(full)))
        end
    end
    report=member_prefix(public,limit;revise=true,challenge)
    for c in cases
        for r in report.rows
            isnothing(r.forecast) && continue
            r.forecast.before==c.before || continue
            for a in r.receipt.answers
                a.reader in c.original.uses || continue
                println((;report.game,r.event,c.study.status,a.result,a.groups,a.losses,
                    removed=c.joint.status,restored=length(c.restored.uses)))
            end
        end
    end
    return (;report.game,cases)
end

function challenge_all(paths)
    file=first(paths)
    isfile(file) && error("Preserve the original comparison")
    result=[challenge_members(p,parse(Int,paths[2])) for p in paths[3:end]]
    T.atomic_json(file,result)
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && challenge_all(ARGS)
