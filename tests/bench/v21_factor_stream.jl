"""Reconstruct every public edit. No command prediction is scored here."""
module PublicFactorAudit
using TddESCat,JSON
const A=TddESCat.AdjacentEffects
const T=TddESCat

function inspect!(counts,rows,frame)
    diagram=A.effect_diagram(rows)
    parts=A.factor_edits(diagram,frame,rows)
    counts[1]+=1
    counts[2]+=length(rows)
    counts[3]+=length(parts.common)
    counts[4]+=length(parts.residual)
    counts[5]+=length(diagram.arrows)
    counts[6]+=diagram.reads
    counts[7]+=length(diagram.deferred)
    counts[8]+=!isempty(diagram.arrows)
    diagram
end

function footprint(diagram,path)
    # Report canonical row-major addresses only to compare with the
    # independent witness audit. Nothing here chooses an action.
    dirs=[diagram.arrows[k] for k in path]
    a,b=sort(dirs;by=d->minimum(reverse(p) for p in d.members))
    anchor=minimum(reverse(p) for p in a.members)
    members=sort!([reverse(p).-anchor for p in a.members])
    (;anchor,members,shift=reverse(a.shift),palette=(diagram.ports[a.source].prior,diagram.ports[b.source].prior))
end

function main(filename)
    game=""
    stream=0
    before=nothing
    cmd=(0,-1,-1)
    paired=ordinary=eligible=total=0
    endpoint=zeros(Int,8)
    windows=zeros(Int,8)
    lengths=Dict{Int,Int}()
    sample=0
    open(filename,"w") do io
        for line in eachline()
            fields=split(line)
            if first(fields)=="reset"
                stream+=1
                game=String(fields[2])
                before=nothing
                cmd=(0,-1,-1)
            elseif first(fields)=="command"
                cmd=Tuple(parse.(Int,fields[2:4]))
                ordinary+=1
            elseif first(fields)=="observe"
                k,ok,h,w,level=parse.(Int,fields[2:6])
                pixels=reshape(hex2bytes(fields[7]),w,h,:)
                frames=[permutedims(view(pixels,:,:,j)) for j in axes(pixels,3)]
                if ok==1
                    paired+=1
                    key=string(paired)
                    c=A.concrete(key,string(paired-1),cmd,before,frames)
                    prior=before
                    for (j,rows) in pairs(c.windows)
                        inspect!(windows,rows,prior)
                        prior=frames[j]
                    end
                    d=inspect!(endpoint,c.endpoint,before)
                    paths=A.closed_factors(d)
                    for path in paths
                        lengths[length(path)]=get(lengths,length(path),0)+1
                    end
                    if length(unique(first(e) for e in c.endpoint))>1 && length(unique(e[2] for e in c.endpoint))>1
                        eligible+=1
                        total+=length(c.endpoint)
                        for path in paths
                            length(path)==2 || continue
                            arrow=d.arrows[first(path)]
                            length(arrow.members)>1 || continue
                            row=footprint(d,path)
                            points=[row.members;[p.+row.shift for p in row.members]]
                            length(unique(first.(points)))>1 && length(unique(last.(points)))>1 || continue
                            port=first(cmd)==6 ? (cmd[3],cmd[2]).-row.anchor : nothing
                            parts=A.factor_edits(d,before,c.endpoint;selection=path)
                            length(parts.common)==2length(arrow.members) || error("incomplete return")
                            record=(;stream,game,step=k,dimensions=(h,w),command=cmd,binding=port,row...,
                                total=length(c.endpoint),common=length(parts.common),residual=length(parts.residual))
                            println(io,JSON.json(record))
                            sample+=1
                        end
                    end
                end
                before=last(frames)
                cmd=(0,-1,-1)
            else
                error("unexpected stream")
            end
        end
    end
    function details(t)
        (;events=t[1],edits=t[2],explained=t[3],residual=t[4],arrows=t[5],
            pair_budget=t[6],deferred=t[7],supported=t[8])
    end
    println(JSON.json((;stream,ordinary,paired,eligible,total,sample,lengths,endpoint=details(endpoint),
        windows=details(windows))))
end
main(only(ARGS))
end
