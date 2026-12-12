using Test, TddESCat

@testset "联合证明换源需重验，保留同源复读" begin
    T=TddESCat
    key=("p","q")
    watch=T.effect_dependency_watch(key...)
    index=T.DependencyIndex()
    T.register_consumer!(index,"port",(kind=:effect_adjudication,);watches=[watch])
    # The joint columns must intersect on one source. Extra observations
    # leaving the designated source unchanged do not move the proof.
    row(s,n,j)=(status=:supported,event=n,joint=j,control_validation=(event=s,))
    for a in 1:2, b in 1:2, left in (false,true), right in (false,true), enabled in (false,true)
        old,new=row(a,3,left),row(b,4,right)
        changed=left!=right || left && a!=b
        @test T.joint_validation_moved(old,new)==changed
        updates=Set{Pair{Tuple{String,String},Tuple{String}}}()
        T.effect_feedback_changed!(updates,index,key,old,new;track_joint=enabled)
        @test collect(updates)==(enabled && changed ? [watch.space=>watch.pattern] : [])
    end
    @test !T.joint_validation_moved(nothing,row(2,3,true))
end
