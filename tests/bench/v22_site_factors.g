# Mark the query separately. Every other observed site is positive,
# negative, or both. Equal incidence classes agree on feasibility,
# including a singleton challenger forced to hold at the query.
if LoadPackage("FinSetsForCAP", false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*", false);
Print("gap ",GAPInfo.Version," CAP ",PackageInfo("CAP")[1].Version,
    " FinSetsForCAP ",PackageInfo("FinSetsForCAP")[1].Version,"\n");

SiteFactor := function(k)
    local rows,r,i,d,keys,answers,p,key,target,indices,f,one,all,challenge;
    # On the query, add the demanded positive as a new row. Keep an
    # opposite observation if present so a contradiction stays visible.
    rows:=[[0,1]];
    indices:=[0];
    for i in [0..3] do
        if i=0 then
            r:=k mod 4;
        elif QuoInt(k,2^(i+1)) mod 2=1 then
            r:=i;
            Add(indices,i);
        else
            continue;
        fi;
        if r mod 2=1 then Add(rows,[i,1]); fi;
        if r>=2 then Add(rows,[i,0]); fi;
    od;
    d:=FinSet([1..Length(rows)]);
    keys:=FinSet(indices);
    answers:=FinSet([0,1]);
    key:=MapOfFinSets(d,List([1..Length(rows)],i->[i,rows[i][1]]),keys);
    target:=MapOfFinSets(d,List([1..Length(rows)],i->[i,rows[i][2]]),answers);
    p:=CoastrictionToImage(key);
    if PreCompose(p,ImageEmbedding(key))<>key or
            Set(List(AsList(Source(p)),i->p(i)))<>Set(AsList(Range(p))) then
        Error("bad observed support");
    fi;
    all:=0;
    if IsColiftable(p,target) then
        f:=Colift(p,target);
        if PreCompose(p,f)<>target then Error("bad absolute-site competitor"); fi;
        all:=1;
    fi;
    challenge:=MapOfFinSets(keys,List(indices,i->[i,Position([false,true],i=0)-1]),answers);
    one:=Position([false,true],PreCompose(key,challenge)=target)-1;
    if one>all then Error("lost singleton extension"); fi;
    Print("site ",k," ",all," ",one,"\n");
end;
for code in [0..31] do SiteFactor(code); od;
QUIT_GAP(0);
