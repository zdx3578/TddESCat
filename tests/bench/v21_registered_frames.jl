"""Retrospective registration of v21_cap_stream.py --levels public windows."""
module RegistrationCheck
using TddESCat,JSON
const A=TddESCat.AdjacentEffects
const N=TddESCat.NativeActionCategory

function verify_pair!(memo,prior,observed,proposal,times)
    delta=proposal.shift
    base=@timed A.aligned_section(prior,observed,delta)
    check=@timed A.aligned_section(prior,observed,delta,memo)
    times[1]+=base.time
    times[2]+=check.time
    a,b=base.value,check.value
    merge(b,(;blocks=0))==a || error("native disagreement")
    length(b.common)==proposal.overlap && length(b.equal)==proposal.matched ||
        error("different aligned overlap")
    sum(prior[i]==observed[i] for (_,i) in b.common)==proposal.fixed || error("different stationary baseline")
    length(b.lost)+length(b.common)==length(prior) && length(b.entered)+length(b.common)==length(observed) ||
        error("incomplete support")
    # Local residuals are read from this receipt for losslessness only.
    restored=copy(prior)
    for (i,j) in b.equal
        restored[j]=prior[i]
    end
    for (_,j) in b.residual
        restored[j]=observed[j]
    end
    for j in b.entered
        restored[j]=observed[j]
    end
    restored==observed || error("lossy registration")
    (;proposal...,equal=length(b.equal),entered=length(b.entered),lost=length(b.lost),
        residual=length(b.residual),classes=maximum(b.classes),b.blocks)
end

function frames_from(payload,h,w)
    raw=hex2bytes(payload)
    images=reshape(raw,w,h,:)
    [permutedims(view(images,:,:,i)) for i in axes(images,3)]
end

function main()
    isnothing(N.contract()) && error("native CAP required")
    N.with_backend(N.contract()) do
        memo=N.SectionMemo()
        times=[0.,0.]
        prior=nothing
        game=""
        command=(0,-1,-1)
        before=nothing
        previous_level=0
        events=windows=paired=observations=distinct=tests=changed=paired_windows=builds=0
        pending=false
        results=NamedTuple[]
        menus=zeros(Int,7)
        for line in eachline()
            words=split(line)
            kind=words[1]
            if kind=="reset"
                pending && error("outstanding public reply")
                game=String(words[2])
                builds+=1
                prior=nothing
                before=nothing
            elseif kind=="command"
                (pending || isnothing(prior)) && error("missing initial read")
                command=Tuple(parse.(Int,words[2:4]))
                menus[first(command)]+=1
                events+=1
                pending=true
            elseif kind=="observe"
                step,valid,h,w,level=parse.(Int,words[2:6])
                !pending && (command=(0,-1,-1))
                frames=frames_from(words[7],h,w)
                observations+=1
                windows+=length(frames)
                boundary=valid==1 ? :continuous : first(command)==7 ? :isolated : :cut
                event=string(observations)
                entry=A.action_frame_diff(event,before,command,prior,frames;boundary,progress=(previous_level,level))
                A.replay(entry;visit=(k,im)->im==frames[k] || error("lost window"))==last(frames) ||
                    error("lost endpoint")
                if valid==1
                    entry.boundary==:continuous && pending || error("ineligible source")
                    paired+=1
                    paired_windows+=length(frames)
                    changed+=!isempty(entry.endpoint)
                    net=A.estimate_registration(prior,last(frames))
                    if !isnothing(net)
                        distinct+=1
                        runs=A.registered_runs(prior,frames,net)
                        if !isempty(runs)
                            check=verify_pair!(memo,prior,last(frames),net,times)
                            verified=NamedTuple[]
                            for run in runs, k in run.start:run.stop
                                start=k==1 ? prior : frames[k-1]
                                stage=A.estimate_registration(start,frames[k])
                                stage.shift==run.shift || error("changed phase")
                                push!(verified,verify_pair!(memo,start,frames[k],stage,times))
                            end
                            push!(results,(;stream=builds,game,step,command,runs,check,verified))
                            tests+=1+length(verified)
                        end
                    end
                elseif !(first(command)==0 || pending)
                    error("unpaired receipt")
                end
                prior=last(frames)
                previous_level=level
                before=event
                pending=false
            else
                error("unrecognized input")
            end
        end
        !pending && events>0 || error("incomplete stream")
        println(JSON.json((;events,builds,windows,paired,paired_windows,observations,distinct,changed,menus,tests,results,
            timing=(;direct=times[1],native_and_check=times[2]),bridge=N.section_cost(memo))))
    end
end
main()
end
