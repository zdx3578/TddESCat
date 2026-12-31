# The labels returned by a coequalizer are arbitrary. Its fibres are not.
ACTestMemberQuotients:=function()
    local edges,p,actual,edges2,k,mask,indices,n,expect,i,labels,b,blocks;
    ACRequireMemberQuotient();
    edges:=[[1,4],[2,3],[3,4]];
    for p in PermutationsList([1..4]) do
        edges2:=List(edges,e->p{e});
        actual:=ACMemberQuotient(6,Concatenation(Reversed(edges2),[[5,5]],edges2),[6,5,5]);
        if actual.projection<>[1,1,1,1,2,3] or actual.forest<>[1,2,3] or
           actual.allowed<>[1] or actual.blocked<>[[2,5],[3,6]] then
            Error("member equation depends on numbering, loops or duplicates");
        fi;
    od;
    actual:=ACMemberQuotient(3,[],[2]);
    if actual.projection<>[1,2,3] or actual.allowed<>[1,3] or actual.forest<>[] or
       ACMemberQuotient(4,edges,[3]).allowed<>[] then Error("invalid isolated or blocked class"); fi;
    if ACQuotientForest([1,2,2,1],2,List(edges,First),List(edges,Last))<>fail or
       ACQuotientForest([1,1,1,1],1,[1,2],[4,3])<>fail or
       ACQuotientForest([1,2,2,1],3,[1,2],[4,3])<>fail or
       ACQuotientForest([2,1,1,2],2,[1,2],[4,3])<>[1,2] then
        Error("split, unsupported identification or empty fibre");
    fi;
    for mask in Tuples([0,1],7) do
        for n in [1,8,22,26] do
            indices:=Filtered([1..n-1],i->mask[1+((i-1) mod 7)]=1);
            expect:=[1];
            for i in [1..n-1] do
                k:=Last(expect);
                if not i in indices then k:=k+1; fi;
                Add(expect,k);
            od;
            if ActionPath(n,indices)<>expect then Error("nonlocal path gluing"); fi;
        od;
    od;
    if ACValidBinding([],[],[]) or ACValidBinding([1..4],[1,1,2,3],[1,3,2,2]) or
       ACValidBinding([1..2],[1,3],[1,3]) then Error("not a kernel pair"); fi;
    labels:=[1,1,2,3];
    for p in PermutationsList([1..4]) do
        b:=[]; b{p}:=labels;
        actual:=ControlBinding(p,labels,b);
        if actual{[1,2]}<>[6,4] or actual[19]<>actual[20] or
           Length(Set(actual{[19..22]}))<>3 then Error("translated kernel changed"); fi;
    od;
    blocks:=ACWireComponents(4,4,[[1,1],[2,2],[2,1],[3,2],[3,2]]);
    if Length(blocks)<>1 or blocks[1][1]<>[1,2,3] or blocks[1][2]<>[1,2] then
        Error("incorrect transitive wiring");
    fi;
    VisibleDiagram(3,[1,1,2,1,1,3],[1,1,1,1,1,1],[1,1,1,1,1,2]);
    JointGoalFiber(4,[1,1,1,2],[[3,3,1,3],[3,3,1,3]]);
    Print("member quotients, 24 relabellings, 128 path masks and translated kernels checked\n");
end;
ACTestMemberQuotients();
