# A successful out-of-sample repair can narrow the next search. More
# examples can remove separators but cannot restore one eliminated by a
# still-live positive or negative example. Retractions require a fresh search.
const MEMBER_METHOD_SPACE="member-revision-method"
member_method_key(proof)="member-method/"*semantic_hash(proof)

function publish_member_methods!(index,forecast,answers,records)
    issued=NamedTuple[]
    isnothing(forecast) && return issued
    studies=get(forecast,:reopenings,())
    isempty(studies) && return issued
    for (reading,answer) in zip(forecast.readings,answers)
        answer.result=="supported" && answer.independent || continue
        for (proof,group) in zip(reading.proofs,answer.groups)
            group=="outside_revision" || continue
            revision=only(s for s in studies if s.definition==proof.definition)
            # A match to an unlabelled patch is not a witness for a new rule.
            pos=findfirst(r->r.definition==proof.definition && r.parent==reading.parent,records)
            isnothing(pos) && continue
            r=records[pos]
            sources=String[p.id for p in revision.sources]
            failures=String[p.id for p in revision.failures]
            columns=[(;c.ink,c.area) for c in revision.columns]
            isempty(columns) && error("Unwitnessed member repair")
            prior=get(revision,:reuse,nothing)
            parent=isnothing(prior) ? nothing : prior.method
            data=(;r.definition,r.event,r.sequence,r.root,example=r.id,reading.reader,proof.revision,
                sources,failures,columns,parent)
            id=member_method_key(data)
            reads=String[r.id,member_area_key(r.event)]
            isnothing(parent) || push!(reads,parent)
            for rows in (revision.sources,revision.failures), row in rows
                push!(reads,row.id,member_area_key(row.event))
            end
            watch=(;kind=:interest,space=MEMBER_METHOD_SPACE,pattern=(r.definition,))
            register_consumer!(index,id,(;kind=:member_method,data);reads,watches=[watch])
            id ∉ index.invalid || error("Invalid member method source")
            push!(issued,(;id,data...))
        end
    end
    return issued
end

function member_method(index,definition,sources,failures)
    ids=get(index.watches,(:interest,MEMBER_METHOD_SPACE,1,definition),())
    isempty(ids) && return nothing
    positive=Set(s.id for s in sources)
    negative=Set(s.id for s in failures)
    chosen=nothing
    for id in ids
        id in index.invalid && continue
        entry=index.owners[id]
        isdisjoint(entry.reads,index.invalid) || continue
        data=entry.origin.data
        entry.origin.kind==:member_method && data.definition==definition && member_method_key(data)==id ||
            error("Changed member method")
        data.example in positive && issubset(data.sources,positive) && issubset(data.failures,negative) || continue
        if isnothing(chosen) || (chosen.sequence,chosen.id)<(data.sequence,id)
            chosen=(;id,data...)
        end
    end
    return chosen
end
