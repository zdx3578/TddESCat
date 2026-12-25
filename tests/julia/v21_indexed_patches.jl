module IndexedPatchTests
using Test, TddESCat
const E=TddESCat.AdjacentEffects

# Move the selection, retaining all unselected fields in place.
function screen(values,selected;vertical=false)
    side=size(first(values),1)
    frame=fill(UInt8(2),side+8,(side+4)*length(values)+4)
    for (i,v) in pairs(values)
        x=3+(i-1)*(side+4)
        frame[5:4+side,x:x+side-1].=v
        i==selected || continue
        frame[[4,5+side],x:x+side-1].=6
    end
    vertical ? permutedims(frame) : frame
end

function probe(mem,frame,cmd)
    held=E.RebindWrite[]
    trace=NamedTuple[]
    edits=E.rebind_predict(mem,frame,cmd;held,trace)
    @test all(t->issubset(t.reads,[r.event for r in mem.records]) &&
        issubset(t.support,t.reads) && issubset(t.counterexamples,t.reads),trace)
    @test sort(held)==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.held]))
    @test all(e->e[4]==e[5]==frame[e[3]+1,e[2]+1],held)
    @test edits==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.edits]))
    claims=filter(t->t.kind==:indexed && t.status==:issued,trace)
    output=copy(frame)
    for t in claims, (_,x,y,a,b) in t.edits
        @assert output[y+1,x+1]==a
        output[y+1,x+1]=b
    end
    (;claims,output,trace)
end

function accept!(mem,frame,command,after;name=nothing)
    E.rebind_learn!(mem,frame,command,(after,);event=name)
    after
end

@testset "被选择内容独立于选择标记，局部作用可在不同方向复用" begin
    for vertical in (false,true), n in (1,2), count in (4,6)
        mem=E.RebindMemory()
        edit=(2,-1,-1)
        undo=(4,-1,-1)
        shift=(1,-1,-1)
        a=repeat(UInt8[3 3 4;3 4 3;3 3 3];inner=(n,n))
        b=repeat(UInt8[8 9 8;8 8 9;8 8 9];inner=(n,n))
        fields=[rotr90(a,i-1) for i in 1:count]
        show_at(i)=screen(fields,i;vertical)
        frame=show_at(1)
        fields[1]=b
        @test isempty(probe(mem,frame,edit).claims)
        frame=accept!(mem,frame,edit,show_at(1);name="a-to-b")
        fields[1]=a
        frame=accept!(mem,frame,undo,show_at(1);name="b-to-a")
        frame=accept!(mem,frame,shift,show_at(count);name="wrap")
        fields[count]=rotr90(b,count-1)
        projected=probe(mem,frame,edit)
        @test length(projected.claims)==1 && projected.output==show_at(count)
        frame=accept!(mem,frame,edit,show_at(count))
        fields[count]=rotr90(a,count-1)
        @test probe(mem,frame,undo).output==show_at(count)
        frame=accept!(mem,frame,undo,show_at(count))
        @test isempty(probe(mem,frame,shift).claims)
        frame=accept!(mem,frame,shift,show_at(count-1);name="short")
        @test probe(mem,frame,shift).output==show_at(count-2)
        E.rebind_break!(mem)
        @test isempty(probe(mem,frame,edit).claims)
    end
end

@testset "对称输入保留方向分歧，反证阻止直接重写" begin
    a=UInt8[3 4 3;4 4 4;3 4 3]
    b=UInt8[8 8 9;8 9 9;8 8 8]
    fields=[a,a,a]
    edit=(1,-1,-1)
    undo=(2,-1,-1)
    shift=(3,-1,-1)
    mem=E.RebindMemory()
    frame=screen(fields,1)
    fields[1]=b
    frame=accept!(mem,frame,edit,screen(fields,1);name="edit")
    fields[1]=a
    frame=accept!(mem,frame,undo,screen(fields,1);name="undo")
    frame=accept!(mem,frame,shift,screen(fields,2);name="move")
    @test isempty(probe(mem,frame,edit).claims)
    fields[2]=rotr90(b)
    frame=accept!(mem,frame,edit,screen(fields,2);name="rotated")
    fields[2]=a
    @test probe(mem,frame,undo).output==screen(fields,2)
    frame=accept!(mem,frame,undo,screen(fields,2);name="back")
    fields[2]=rotr90(b)
    @test probe(mem,frame,edit).output==screen(fields,2)
    fields[2]=a
    frame=accept!(mem,frame,edit,screen(fields,2);name="contradiction")
    refusal=probe(mem,frame,edit)
    @test isempty(refusal.claims)
    @test any(r->r.kind==:indexed && r.status==:counterexample &&
        "contradiction" in r.counterexamples,refusal.trace)
    @test E.rebind_withdraw!(mem,"contradiction")
    @test isempty(probe(mem,frame,edit).claims)
end
@testset "推演到尚未读过的原点，保留单独的移动和局部拒答" begin
    cmd=(2,-1,-1)
    edit=E.IndexedPatchCase("first",cmd,(2,1),(2,1),UInt8[2],UInt8[7],Int[])
    patch=E.IndexedPatch((6,9),0x04,0x00,[(0,0),(2,0)],[(1,0)],[edit])
    @test isnothing(E.patch_rewrite(patch,[edit],cmd,(4,1),UInt8[2]))
    @test E.patch_rewrite(patch,[edit],cmd,(2,1),UInt8[2])==UInt8[7]
    @test length(patch.history)==1
    for vertical in (true,false)
        mem=E.RebindMemory()
        a=UInt8[3 3 4;3 4 3;3 3 3]
        b=UInt8[8 9 8;8 8 9;8 8 9]
        fields=[rotr90(a,i) for i in 0:4]
        show(i)=screen(fields,i;vertical)
        p=show(1)
        fields[1]=b
        q=accept!(mem,p,cmd,show(1);name="edit")
        fields[1]=a
        r=accept!(mem,q,(4,-1,-1),show(1);name="undo")
        s=accept!(mem,r,(1,-1,-1),show(5);name="move")
        original=probe(mem,s,cmd)
        @test length(original.claims)==1
        next=show(3)
        # A hypothetical continuation rebinds only the current public
        # reading. It has no authority to create a training transition.
        projected=deepcopy(mem)
        projected.observed=next
        projected.roles=E.rebind_roles(E.rebind_bodies(next))
        refusal=probe(projected,next,cmd)
        @test isempty(refusal.claims) && refusal.output==next
        @test any(row->row.kind==:indexed && row.status==:unconfirmed &&
            isempty(row.edits) && isempty(row.held),refusal.trace)
        @test probe(mem,s,cmd).output==original.output
    end
end
end
