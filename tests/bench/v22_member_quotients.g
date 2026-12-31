# Run from the repository root after setting the native package search path.
# Optionally read the trusted systems.g and repeat/systems.g produced by the
# public receipt reproduction (set V22_MEMBER_SYSTEMS to its output directory).
SetPackagePath("ActionCognition","gap/ActionCognition");
if LoadPackage("ActionCognition",false)<>true then Error("missing ActionCognition"); fi;
SetPrintFormattingStatus("*stdout*",false);
Print("gap ",GAPInfo.Version," CAP ",PackageInfo("CAP")[1].Version,
      " FinSetsForCAP ",PackageInfo("FinSetsForCAP")[1].Version,"\n");

# Slow, independent least fixed point. Does not use either CAP implementation
# or the forest checker. The skeletal result is measured, never consumed.
ACAuditMemberSystem:=function(n,pairs,excluded)
    local q,labels,old,p,images,candidates,all,choices,legs,other;
    q:=ACMemberQuotient(n,pairs,excluded);
    labels:=[1..n]+0;
    repeat
        old:=ShallowCopy(labels);
        for p in pairs do labels{p}:=List(p,x->Minimum(labels{p})); od;
    until old=labels;
    images:=List(labels,i->Position(Set(labels),i));
    if images<>q.projection or q.allowed<>Difference(Set(images),Set(images{excluded})) then
        Error("ordinary quotient differs from least relation");
    fi;
    if n<=5 then
        # Every Boolean observation respecting the generators and exclusions
        # has exactly one factor, including the empty and full observations.
        all:=Filtered(Combinations([1..n]),x->Intersection(x,excluded)=[] and
            ForAll(pairs,e->(e[1] in x)=(e[2] in x)));
        candidates:=List(Combinations(q.allowed),choices->Filtered([1..n],x->images[x] in choices));
        if Set(candidates)<>Set(all) or Length(candidates)<>Length(all) then
            Error("membership decision has no unique factor");
        fi;
    fi;
    legs:=List([1,2],i->MapOfFinSets(FinSet1(Length(pairs)),List(pairs,e->e[i]),FinSet1(n)));
    other:=AsList(ProjectionOntoCoequalizer(legs));
    return labels<>List(other,i->Position(other,i));
end;

ACAuditMemberBatch:=function(n,batch)
    local wrong,pairs,omitted;
    wrong:=0;
    for pairs in batch do
        omitted:=[];
        if n=17 then omitted:=Difference([1..17],Intersection([1..16],Set(Flat(pairs)))); fi;
        if ACAuditMemberSystem(n,pairs,omitted) then wrong:=wrong+1; fi;
    od;
    Print("width ",n," checked ",Length(batch)," ordinary differences 0 skeletal differences ",wrong,"\n");
end;
for width in [2..5] do
    ACAuditMemberBatch(width,Combinations(Combinations([1..width],2)));
od;
for wiring in Combinations(Cartesian([1..3],[1..3])) do
    blocks:=ACWireComponents(3,3,wiring);
    if Set(Concatenation(List(blocks,Last)))<>Set(wiring) then Error("lost wire"); fi;
od;
Print("all 512 three by three wiring diagrams checked\n");
if IsBound(GAPInfo.SystemEnvironment.V22_MEMBER_SYSTEMS) then
    for suffix in ["/systems.g","/repeat/systems.g"] do
        Read(Concatenation(GAPInfo.SystemEnvironment.V22_MEMBER_SYSTEMS,suffix));
        ACAuditMemberBatch(17,systems);
        Unbind(systems);
    od;
fi;
QUIT_GAP(0);
