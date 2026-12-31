# Validate a saved interface before attempting to take donors. Width is
# counted in incoming images, whereas a relation has two tests for each
# of the remaining images and one test for the selected role.
function transfer_shape(archive)
    rule=last(archive.chain)
    (;headers,phase,output)=rule.body
    phase=="before" && output==1 && all(==(1),headers) || return nothing
    p=get(archive,:portable,false)
    p===false && return nothing
    if p===true
        n=length(headers)
        n>=3 && isodd(n) || return nothing
        return (;peers=(n-1)÷2,program=nothing)
    end
    p.version===1 && p.phase==phase && p.width>=3 && !isempty(p.ports) &&
        allunique(p.ports) && 2p.width-3+length(p.ports)==length(headers) &&
        all(pair->length(pair)==2 && first(pair)!=last(pair) &&
            all(i->i isa Int && !iszero(i) && i<=p.width,pair),p.ports) || return nothing
    (;peers=p.width-2,program=p)
end

function transfer_columns(d,inputs,program,groups,roots,invalid)
    events=String[]
    columns=BitVector[]
    isnothing(program) && return (;columns,events)
    width=length(d.frame)
    length(inputs)==program.width && all(input->length(input)==width,inputs) || return nothing
    lag=maximum(pair->max(0,-minimum(pair)),program.ports)
    slot=length(d.samples)+1
    if lag>0
        lag<slot || return nothing
        reads=D.source_ids(d)
        first(reads)==d.anchor && last(reads)==d.before && allunique(reads) || return nothing
        incidence=T.ExperimentSearch.derive_order(N.CHANNEL[],slot)
        for i in slot-lag:slot-1
            prior=d.samples[i]
            hasproperty(prior,:before) && prior.before==reads[i] && D.legal(prior.command) &&
                size(prior.frame)==size(d.frame) && incidence.input[i+1]==i || return nothing
        end
        for i in slot-lag:slot
            ref=reads[i]
            group=T.confirmation_group(groups,ref)
            (isnothing(group) || !isdisjoint((ref,group),roots) || !isdisjoint((ref,group),invalid)) &&
                return nothing
            push!(events,ref)
        end
    end
    for pair in program.ports
        push!(columns,reading(d,1:width,slot,inputs,pair))
    end
    (;columns,events)
end
