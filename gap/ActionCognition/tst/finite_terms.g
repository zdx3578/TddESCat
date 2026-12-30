# The teacher only supplies witnessed argument/result rows. No business
# predicate, colour, role name or root index is given to the constructor.
ACTestFiniteTerms := function()
    local state,signature,rows,all,broken,missing,first,rest,other,heads,t;
    state:=rec();
    signature:=[[1,2,2,1],[2,1,0,1,1,0],[3,1,1,1,0,0,0,1]];
    rows:=[[0,0,0,0,0,0],[0,0,1,0,0,1],[0,1,0,1,0,0],[0,1,1,0,1,0],[0,1,2,0,0,1]];
    all:=ACFiniteTerms(state,[2,16],[2,2,2],[1,1,1],signature,rows,0,100);
    if all{[1..5]}<>[1,0,5,5,35] or all[6]<1 then Error("incomplete typed closure"); fi;
    heads:=all{[Length(all)-12+1..Length(all)]};
    if ForAny([1,5,9],i->heads[i]<1 or heads[i+1]<>1 or heads[i+2]<>0 or heads[i+3]<>0) then
        Error("wrong finite roots");
    fi;
    first:=ACFiniteTerms(state,[2,16],[2,2,2],[1,1,1],signature,rows,0,1);
    if first[2]=0 then Error("lost generation continuation"); fi;
    rest:=ACFiniteTerms(state,[2,16],[2,2,2],[1,1,1],signature,rows,first[2],100);
    if rest<>all then Error("resumed a different closure"); fi;
    # Keep no more than the native hot set, even for abandoned pages.
    for t in [1..64] do
        first:=ACFiniteTerms(state,[2,16],[2,2,2],[1,1,1],signature,rows,0,1);
    od;
    if Length(state.finiteTerms)<>16 then Error("unbounded finite frontier cache"); fi;
    rest:=ACFiniteTerms(state,[2,16],[2,2,2],[1,1,1],signature,rows,first[2],100);
    if rest<>all then Error("reused a wrong native page"); fi;
    for t in [1..5] do
        missing:=ACFiniteTerms(state,[2,16],[2,2,2],[1,1,1],signature,rows{Difference([1..5],[t])},0,100);
        heads:=missing{[Length(missing)-11..Length(missing)]};
        if missing[4]<>4 or heads{[2,6,10]}<>[2,2,2] then Error("invented missing label"); fi;
    od;
    broken:=ACFiniteTerms(state,[2,16],[2,2,2],[1,1,1],signature,
        Concatenation(rows,[[7,7,7,1,0,0]]),0,100);
    if broken{[Length(broken)-11..Length(broken)-8]}<>[0,0,1,6] then Error("missing original conflict"); fi;
    # A non-Boolean output and a new signature, including a composition.
    other:=ACFiniteTerms(state,[2,3],[2],[2],[[2,2,0,2,1,2,0]],[[0,2],[1,0],[2,1]],0,100);
    if other[5]<>3 or other{[Length(other)-3..Length(other)-2]}<>[3,1] then Error("fixed output vocabulary"); fi;
    Print("finite term image and closure checked 5 shapes 32 predicates 3 roots\n");
end;
ACTestFiniteTerms();
