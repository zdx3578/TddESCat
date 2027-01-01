# Direct checks exercise the package without opening a second protocol.
if not IsBoundGlobal("ACFiniteAction") then
    SetPackagePath("ActionCognition",INPUT_FILENAME(){[1..Length(INPUT_FILENAME())-Length("tst/testall.g")]});
    if LoadPackage("ActionCognition",false)<>true then Error("missing ActionCognition"); fi;
fi;
ACTestFinite := function()
    local key, mask, read, next, n, answer, i, peers, agrees, seen, refused, total;
    total:=0;
    for n in [0..3] do
        for key in Tuples([1,3],n) do
            for read in Tuples([1,2],n) do
                for next in Tuples([1,2],n) do
                    for mask in Tuples([0,1],n) do
                        answer:=ACFiniteAction(key,read,next,mask);
                        seen:=0; refused:=0;
                        for i in [1..n] do
                            peers:=Filtered([1..n],j->key[j]=key[i] and mask[j]=1);
                            agrees:=Filtered(peers,j->read[j]=read[i] and next[j]=next[i]);
                            if mask[i]=0 then
                                if answer{[4*i+2..4*i+4]}<>[0,0,0] then Error("invented support"); fi;
                            elif answer[4*i+2]<>Minimum(agrees) then Error("wrong representative");
                            elif Length(peers)=Length(agrees) then
                                seen:=seen+1;
                                if answer[4*i+3]<>1 or answer[4*i+4]<>0 then Error("lost stable row"); fi;
                            else
                                refused:=refused+1;
                                if answer[4*i+3]<>2 or not answer[4*i+4] in Difference(peers,agrees) then
                                    Error("missing original counterexample");
                                fi;
                            fi;
                        od;
                        if answer{[2..4]}<>[seen,refused,n-seen-refused] then Error("bad coverage"); fi;
                        total:=total+1;
                    od;
                od;
            od;
        od;
    od;
    Print("finite actions checked ",total,"\n");
end;
ACTestFinite();
ACRequireFiniteOperations(CanCompute);
for unavailable in ACFiniteRequirements do
    if ACMissingFiniteOperations(function(cat,op)
        return op<>unavailable and CanCompute(cat,op);
    end)<>[unavailable] then Error("missing operation escaped startup check"); fi;
od;
Print("finite startup requirements checked ",Length(ACFiniteRequirements),"\n");
ReadPackage("ActionCognition","tst/sections.g");
ReadPackage("ActionCognition","tst/generators.g");
ReadPackage("ActionCognition","tst/finite_terms.g");
ReadPackage("ActionCognition","tst/structure_factors.g");
ReadPackage("ActionCognition","tst/member_quotients.g");
ReadPackage("ActionCognition","tst/predicate_regions.g");
QUIT_GAP(0);
