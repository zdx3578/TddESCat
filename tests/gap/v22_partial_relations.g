# Integer names for objects are local to each diagram. One unused object
# represents all external points, since paths only observe equality.
Read("tests/gap/v22_relation_induction.g");;

CheckPartial := function(index, history, query, n, witnesses)
    local options, choices, allowed, support, match, alternative, peer,
          equality, candidate, subject, left, right, path, test, trueMap,
          boolean, embedding, integers, valid, result, single;
    integers:=[1..n];
    choices:=FinSet(integers);
    boolean:=FinSet([1,2]);
    if ForAny(history,entry->entry[1]=query) then Error("already known"); fi;
    if Set(Concatenation([query],Flat(history),Flat(List(witnesses,x->x[1]))))<>[1..n-1] then
        Error("not exactly one fresh object");
    fi;
    for peer in witnesses do
        for equality in peer[2] do RelationLaw([history,peer[1]],equality); od;
    od;
    support:=[];
    for candidate in integers do
        alternative:=Concatenation(history,[[query,candidate]]);
        valid:=true;
        for peer in witnesses do
            for equality in peer[2] do
                for subject in integers do
                    left:=ObservedPath([alternative,peer[1]],equality[1],subject);
                    right:=ObservedPath([alternative,peer[1]],equality[2],subject);
                    if left<>fail and right<>fail and left<>right then valid:=false; break; fi;
                od;
                if not valid then break; fi;
            od;
            if not valid then break; fi;
        od;
        Add(support,Position([false,true],valid));
    od;
    test:=RelationMapping(choices,support,boolean);
    trueMap:=RelationMapping(choices,List(integers,x->2),boolean);
    embedding:=EmbeddingOfEqualizer(choices,[test,trueMap]);
    if PreCompose(embedding,test)<>PreCompose(embedding,trueMap) then Error("not equal"); fi;
    result:=List(AsList(Source(embedding)),x->embedding(x)-1);
    if Set(result)<>Filtered([0..n-1],i->support[i+1]=2) then Error("missing solution"); fi;
    Print("PARTIAL ",[index,SortedList(result)],"\n");
end;;
