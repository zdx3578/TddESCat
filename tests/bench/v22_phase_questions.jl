# A proposal is a question for a separate paid experiment. It can never vote
# in action arbitration. It reads only the current input and earlier effects.
function lost_stage(d,s)
    for p in sort!(collect(keys(s.words)))
        w=d.words[s.words[p]]
        length(w)>1 || continue
        prior=first(w)[2]
        endpoint=last(w)[3]
        for (k,_,value) in w
            value in (prior,endpoint) && continue
            return (;event=s.event,site=p,phase=k,observed=value,prior,endpoint)
        end
    end
    nothing
end

function unpaired(d)
    rows=[s for s in d.samples if first(s.command)==6 && s.frame==d.frame]
    labels=N.labels([(s.phases,s.words) for s in rows])
    for label in unique(labels)
        group=findall(==(label),labels)
        sample=rows[first(group)]
        all(i->rows[i].command==sample.command,group) || continue
        loss=lost_stage(d,sample)
        isnothing(loss) || return (;sample.event,sample.command,loss)
    end
    nothing
end

function discover(d,paid,seeds;balanced=false)
    rows=[s for s in d.samples if first(s.command)==6 && s.frame==d.frame]
    length(rows)>=2 || return nothing
    labels=N.labels([(s.phases,s.words) for s in rows])
    spent=(Dict{Int,Int}(),Dict{Int,Int}())
    if balanced
        for s in unique(r->r.command,rows), a in 1:2
            v=s.command[a+1]
            spent[a][v]=get(spent[a],v,0)+1
        end
    end
    options=Dict{G.Command,NamedTuple}()
    pairs=Set{Tuple{Int,Int}}()
    classes=unique(labels)
    for label in classes
        group=findall(==(label),labels)
        length(group)>=2 || continue
        loss=lost_stage(d,rows[first(group)])
        isnothing(loss) && continue
        xs=Set(rows[i].command[2] for i in group)
        ys=Set(rows[i].command[3] for i in group)
        left,right=extrema(xs)
        top,bottom=extrema(ys)
        any(i->labels[i]!=label && left<=rows[i].command[2]<=right &&
            top<=rows[i].command[3]<=bottom,eachindex(rows)) && continue
        # Only neighbouring witnesses in either order can open a question.
        # No enumeration of the grid or of all witnessed coordinate pairs.
        distinct=unique(i->rows[i].command,group)
        for axis in (2,3)
            order=sort(distinct;by=i->(rows[i].command[axis],rows[i].command[5-axis]))
            for k in 2:length(order)
                join=minmax(order[k-1],order[k])
                join in pairs && continue
                push!(pairs,join)
                i,j=join
                _,x,y=rows[i].command
                _,u,v=rows[j].command
                mx,my=(x+u)÷2,(y+v)÷2
                parents=[rows[i].event,rows[j].event]
                fresh=count(p->p ∉ seeds,parents)
                for (a,b) in ((x,v),(u,y),(x,my),(u,my),(mx,y),(mx,v),(mx,my))
                    c=(6,a,b)
                    c in paid && continue
                    product=a in xs && b in ys
                    rank=(-fresh,Int(!product),abs(x-u)+abs(y-v),c,i,j)
                    body=(;command=c,kind=product ? "product" : "interval",parents,loss)
                    if balanced
                        counts=(get(spent[1],a,0),get(spent[2],b,0))
                        demand=(;addresses=length(distinct),axes=counts,classes=length(classes))
                        rank=(demand.addresses,maximum(counts),sum(counts),rank...)
                        body=(;body...,demand)
                    end
                    haskey(options,c) && options[c].rank<=rank && continue
                    options[c]=(;rank,body)
                end
            end
        end
    end
    isempty(options) && return nothing
    winner=argmin(q->q.rank,values(options)).body
    body=(;version=balanced ? 2 : 1,before=d.before,winner...,pool=length(options),pairs=length(pairs),control=false)
    (;body...,id=T.semantic_hash(body))
end

function cohort(d,ticket,seeds)
    plan=ticket["generated_reads"]
    hasproperty(plan,:region) || error("Proposed a command with no ordered claim")
    claim=plan.region
    any(o->o.added>0,claim.options) || error("No missing observations")
    # Remove the complete observed response class, not just the few events
    # used to bound this address. Hold the input and terminal readings fixed
    # in a separate masking arm. Unknown windows are never used as answers.
    refs=String[]
    masked=G.begin!(G.History(),d.anchor,d.frame)
    masked.before=d.before
    masked.words=d.words
    for s in d.samples
        same=s.frame==d.frame && first(s.command)==first(plan.command) && any(o->
            o.phases==s.phases && length(s.words)==length(o.words) &&
            all(w->haskey(s.words,w[1]) && d.words[s.words[w[1]]]==w[2],o.words),claim.options)
        if same
            push!(refs,s.event)
            push!(masked.samples,G.Sample(s.before,s.event,s.command,s.frame,s.writes,Dict{Int,Int}(),0))
        else
            push!(masked.samples,s)
        end
    end
    length(refs)>=2 || error("No complete support class")
    (;all=refs,initial=filter(in(seeds),refs),masked=G.phase_region(masked,plan,Set{String}()))
end

function challenge_group(k,deltas,obs,ticket,receipt,removed)
    receipt.status=="settled" || return nothing
    retired=ticket["generated_reads"].region.id
    function cut(refs)
        isempty(refs) && return nothing
        index=deepcopy(k.dependencies)
        T.invalidate_dependents!(index,refs)
        retired in index.invalid && retired ∉ k.dependencies.invalid &&
            issubset(refs,index.owners[retired].reads) || error("Incomplete class withdrawal")
        # Every older sample is outside the contiguous surviving suffix.
        restored=reconstruct(deltas,last(refs),obs,ticket)
        isnothing(restored) || isdisjoint(restored.reads,refs) || error("Reused class evidence")
        (;refs,retired,restored)
    end
    (;all=cut(removed.all),initial=cut(removed.initial),removed.masked)
end
