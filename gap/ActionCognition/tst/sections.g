# Direct checks work with rooted facts, including sources no longer active.
ACTestSections := function()
    local cases,mixed,retractions,word,atoms,facts,i,j,whole,gaps,known,expected,
          without,byOrder,r,part,proof,large,model,values;
    cases:=0; mixed:=0; retractions:=0;
    for word in Tuples([0,1,2],3) do
        atoms:=[]; facts:=[]; gaps:=[]; known:=Difference(Set(word),[0]);
        for i in [1..3] do
            if word[i]=0 then
                Add(gaps,i); Add(atoms,ACLocalSections(3,[]));
            else
                r:=[i,[word[i]],[i]];
                Add(facts,r); Add(atoms,ACLocalSections(3,[r]));
            fi;
        od;
        whole:=ACLocalSections(3,facts);
        for byOrder in PermutationsList([1,2,3]) do
            part:=atoms{byOrder};
            if ACJoinSections(ACJoinSections(part[1],part[2]),part[3])<>whole
                or ACJoinSections(part[1],ACJoinSections(part[2],part[3]))<>whole
                or ACJoinSections(whole,whole)<>whole then Error("section order"); fi;
        od;
        if Length(known)>1 then
            expected:=-1;
            if Length(gaps)>0 then expected:=-2; mixed:=mixed+1; fi;
            if Length(whole.conflict)<>2 or Set(whole.conflict,j->whole.rows[j][2][1])<>known then
                Error("lost conflict");
            fi;
        elif Length(gaps)>0 then expected:=0;
        else expected:=known[1]; fi;
        if whole.code<>expected or whole.values<>known or
           Flat(List(whole.gaps,p->[p[1]..p[2]]))<>gaps then Error("hidden unknown"); fi;
        for i in [1..3] do
            without:=Filtered(facts,r->r[1]<>i);
            if ACWithdrawSections(whole,[i])<>ACLocalSections(3,without) then Error("retained orphan"); fi;
            retractions:=retractions+1;
        od;
        cases:=cases+1;
    od;
    proof:=ACLocalSections(4,[[1,[1,2],[1]],[2,[2,3],[2]],[3,[1,3],[3]]]);
    if proof.code<>-2 or proof.conflict<>[1,2,3] or
        ForAny([1..3],i->not IsEmpty(ACWithdrawSections(proof,[i]).conflict)) then Error("pairwise trap"); fi;
    proof:=ACLocalSections(1,[[1,[2],[7]],[1,[2],[8]]]);
    if ACWithdrawSections(proof,[7]).code<>2 or ACWithdrawSections(proof,[7,8]).code<>0 or
       proof.rows<>[[1,[2],[7,8]]] or ACLocalSections(0,[]).code<>0 then Error("lost alternative"); fi;
    # 2^80 possible tuples. Two rows suffice for the entire certificate.
    values:=List([1..80],i->[1,2]);
    model:=rec(key:=[1..80],table:=[[List(values,x->1),1,[1,3]],[List(values,x->2),2,[2]]]);
    large:=ACScopeLookup(model,values);
    if large.code<>-2 or large.gaps<>[[2,2^80-1]] or Length(large.rows)<>2
        or large.rows[2][1]<>2^80 then Error("sparse rank"); fi;
    if [cases,mixed,retractions]<>[27,6,81] then Error("incomplete sections"); fi;
    Print("rooted sections checked ",cases," mixed ",mixed," withdrawals ",retractions,"\n");
end;
ACTestSections();
