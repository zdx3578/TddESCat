using Test,TddESCat

@testset "点击共同条带的范围由未解释的写入和最小区别决定" begin
    T=TddESCat
    function screen(n;extra=false)
        m=zeros(UInt8,10,24)
        m[1,:].=7
        m[1,1:n].=8
        m[5,[5,9,13]].=5
        m[4:6,18:20].=5
        extra && (m[8,15]=9)
        return m
    end
    function paid(n,x;old=screen(n-1),new=screen(n),effects=nothing)
        sample=(before_id="e$(n-1)",event_id="e$n",action=6,before=old,after=new)
        return (;sample,effects,action=T.click_action((x,4)))
    end
    function predict(h,x;kwargs...)
        T.freeze_response_operator(h,last(h).sample.event_id,last(h).sample.after,T.click_action((x,4));kwargs...)
    end
    prefix=NamedTuple[paid(1,4),paid(2,8)]
    tied=predict(prefix,12)
    @test tied.domain.reason=="uniform"
    @test tied.scope==["e1","e2"]
    @test predict([paid(1,4),paid(2,4)],12).status=="unseen"
    mixed=[prefix;paid(3,18;new=screen(3;extra=true))]
    p=predict(mixed,12)
    @test p.domain.reason=="consistent"
    @test p.domain.quiet==[true,true,false]
    @test p.domain.minimal==[[2],[3],[4],[5]]
    @test p.scope==["e1","e2"] && p.status=="forecast"
    @test predict(mixed,12;domains=false).status=="unseen"
    @test predict(mixed,17).status=="unseen"
    ambiguous=predict([prefix;paid(3,4;new=screen(3;extra=true))],12)
    @test ambiguous.status=="unseen" && ambiguous.domain.reason=="inseparable"
    @test p.domain.separation.conflict.core==[1,3]
    @test all(x->length(x.key)==length(x.remove),p.domain.separation.deletions)
    @test ambiguous.domain.separation.conflict.core==[1,3]
    if haskey(ENV,"TDDE_SEPARATION_CASE")
        T.atomic_json(ENV["TDDE_SEPARATION_CASE"],(;mixed=p.domain,ambiguous=ambiguous.domain))
    end
    held=[prefix;paid(3,12;new=screen(2))]
    @test predict(held,18).domain.reason=="new_form"
    @test predict(held,18).status=="unseen" && predict(held,18;domains=false).status=="forecast"

    # Masking the negative leaves the same clock and the same positive
    # support but removes the need for a distinguishing column.
    without=predict(mixed,12;domain_excluded=("e3",))
    @test without.domain.reason=="uniform" && without.domain.events==["e1","e2"]
    @test p.scope==without.scope && p.parts==without.parts && p.domain!=without.domain
    @test predict(mixed,12)==p
    @test predict(held,18;domain_excluded=("e3",)).domain.reason=="uniform"
    @test predict(held,18;domain_excluded=("future",)).domain.reason=="new_form"
    @test predict(mixed,18;domain_excluded=("e3",))==predict(mixed,18)
    @test !hasproperty(predict(mixed,12;domain_excluded=("e1","e3")),:domain)
    clocks=filter(t->t.kind=="clock",p.parts)
    rows=T.response_timeline(mixed,1:3,IdDict())
    @test T.strip_contact(rows[1],[clocks;clocks],3)
    @test !T.strip_contact(rows[3],[clocks;clocks],1)
    @test !T.strip_contact(rows[1],clocks,4)
    disrupted=(;rows[1]...,pattern=(windows=[(edits=ones(8),),(edits=ones(4),)],))
    @test !T.strip_contact(disrupted,clocks,3)
end

@testset "单条点击撤证只匹配已经发生的同一连续前缀" begin
    T=TddESCat
    frame=zeros(UInt8,3,3)
    id(n)="e-0123456789abcdef-"*T.command_id(n)
    trial(n,a)=(;sample=(;event_id=id(n),before_id=id(n-1),action=a,before=frame,after=frame),effects=nothing)
    rows=[trial(2,6),trial(3,1)]
    @test T.click_withdrawal(rows,id(3),2)==(id(2),)
    @test T.click_withdrawal(rows,id(3),nothing)==()
    @test T.click_withdrawal(rows,id(3),3)==()
    @test T.click_withdrawal(rows,id(3),4)==()
    @test T.click_withdrawal(rows,id(4),2)==()
    @test T.click_withdrawal([trial(2,6),trial(3,7)],id(3),2)==()
end
