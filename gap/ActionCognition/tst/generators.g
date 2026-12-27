ACTestGainMethods := function()
    local generated,rows,cols,child,another,code,q,reader,n,g,a,v,expected,trial,i,j,x,y,checks,plan,swapped,pairs,demand,actual;
    generated:=[ACGainRoot];
    child:=ACModifyGenerator(ACGainRoot,[[6,8,2,32,18]]);
    if child.site<>2 then Error("did not select the most repeated subgraph"); fi;
    Add(generated,child.code);
    another:=ACModifyGenerator(ACGainRoot,[[6,8,8,32,18]]);
    if another.site<>3 then Error("waste selection ignored evidence"); fi;
    Add(generated,another.code);
    child:=ACModifyGenerator(child.code,[[6,2,2,8,6]]);
    another:=ACModifyGenerator(another.code,[[6,8,2,18,18]]);
    if child.site<>3 or another.site<>2 or child.code<>another.code
        or ACModifyGenerator(child.code,[[6,2,2,6,6]]).site<>0
        or ACModifyGenerator(ACGainRoot,[[6,1,1,4,4]]).site<>0 then
        Error("failed to compose or terminate graph edits");
    fi;
    Add(generated,child.code);
    plan:=ACGainPairPlan(child.code);
    if plan=fail or IsMutable(plan) or plan<>ACPublishedPairs or
       ACReleasePairs("0\n",child.code)<>fail or plan.proof.equal<>[1] or
       plan.proof.different<>[2,3] or plan.weight<>1 then
        Error("unbound or mutable pair scan");
    fi;
    if ACPairFibre(2,[1,2,3],[1,1,-2])<>fail or
       ACPairFibre(3,[1,1],[1,-1])<>fail or ACPairFibre(3,[1,2],[1,1])<>fail then
        Error("accepted a union or a varying weight");
    fi;
    swapped:=ACPairFibre(3,[4,6,5,7],[-2,2,2,-2]);
    if swapped.equal<>[3] or swapped.different<>[1,2] or swapped.weight<>-2 then
        Error("fixed pair mask or coefficient");
    fi;
    q:=ACInstantiateGain(child.code,[1,2,3,1],[[1,2,1,1],[2,2,1,1]],[2,1,2],[1,1,1,2]);
    if ACGainPairScan(rec(byGroup:=false,same:=true,weight:=-2),q).gains<>[-2,-2,-2] then
        Error("lost axes while transporting a pair scan");
    fi;
    q:=ACInstantiateGain(child.code,List([1..30],i->1),[[1..30]],[1,1],[1..30]);
    trial:=ACGainPairScan(plan,q);
    if trial.gains<>fail or trial.work<>[2,11,45,45] or ACRunGain(q).gains<>[435,435] then
        Error("dense scan lost work or failed to fall back");
    fi;
    demand:=ACGainDemand(child.code,plan);
    if demand=fail or demand<>ACPublishedDemand or IsMutable(demand) or
       ACReleaseDemand("0\n",child.code,plan,ACPairReceipts)<>fail or
       ACReleaseDemand("0\n",child.code,fail,ACPairReceipts)<>fail or
       ACGainDemand(ACGainRoot,plan)<>fail then
        Error("unverified demand graph");
    fi;
    for n in [5..19] do
        # Equal endpoints alone cannot justify removing the anchor.
        for g in [List([1..n],i->1),List([1..n],i->1+i mod 2),
                  Concatenation([1,2],List([1..n-2],i->1))] do
            cols:=[[1..n],Reversed([1..n]),List([1..n],i->1+i mod 3),g];
            for a in [g,[1..n],cols[3]] do
                q:=ACGenerateGain(child.code,g,cols,[2,3,1,4,2],a);
                trial:=ACRunGain(q);
                if trial<>ACRunGain(q,ACGainRunPairs) then Error("wrong run multiplicities"); fi;
                actual:=ACGainSelect(g,cols,[2,3,1,4,2],a,2);
                v:=Maximum(trial.gains);
                if actual[3]<>v or actual{[13..Length(actual)]}<>Positions(trial.gains,v)
                   or actual[8]<>1 or (actual[4]=3 and (Length(Set(g))<>1 or
                      actual[11]<>0 or actual[12]<>actual[2]-1)) then
                    Error("unverified projected count or missing alias");
                fi;
            od;
        od;
    od;
    for n in [1..32] do
        cols:=[];
        for i in [1..n] do Append(cols,[[1,0],[3,i],[5,0],[7,i]]); od;
        if ACGainTermImage(n)<>ACGainImage(cols) then Error("wrong inverse of gain image"); fi;
    od;
    for code in generated do
        cols:=[[2,1,1],[1,2,1],[1,2,2]];
        q:=ACGenerateGain(code,[1,1,1],cols,[3,2,3,1,1,2],[1,2,2]);
        v:=ACGenerateGain(code,[1,1,1],cols{[3,2,3,1,1,2]},[1..6],[1,2,2]);
        if q<>v or ACRunGain(q)<>ACRunGain(v) then Error("alias order changed program"); fi;
        q:=ACGenerateGain(code,[1],[[1]],[1,1,1],[1]);
        if ACRunGain(q).gains<>[0,0,0] then Error("lost single-class aliases"); fi;
    od;
    checks:=0;
    for n in [1..4] do
        rows:=Tuples([1..Minimum(n,2)],n);
        for g in rows do
            for a in rows do
                cols:=Concatenation(rows,[g,a]);
                expected:=[];
                for reader in cols do
                    v:=[0,0,0,0];
                    for i in [1..n] do
                        for j in [1..i-1] do
                            if g[i]<>g[j] then continue; fi;
                            v[1]:=v[1]+1;
                            if reader[i]=reader[j] then v[2]:=v[2]+1; fi;
                            if a[i]=a[j] then v[3]:=v[3]+1; fi;
                            if reader[i]=reader[j] and a[i]=a[j] then v[4]:=v[4]+1; fi;
                        od;
                    od;
                    Add(expected,v);
                od;
                for code in generated do
                    q:=ACGenerateGain(code,g,cols,[1..Length(cols)],a);
                    trial:=ACRunGain(q);
                    pairs:=ACGainPairScan(plan,q);
                    if pairs.gains<>trial.gains or pairs.work[1]<>1 then
                        Error("pair plan changed a definition or an alias");
                    fi;
                    for i in [1..Length(cols)] do
                        x:=i;
                        if not IsEmpty(q.readProjection) then x:=q.readProjection[i]; fi;
                        if ACPartitionKey(cols[i])<>q.readings[x] then Error("lost definition"); fi;
                        y:=[4*x-3..4*x];
                        if not IsEmpty(q.termProjection) then y:=q.termProjection{y}; fi;
                        v:=expected[i];
                        if trial.counts{y}<>v or trial.gains[i]<>v[1]-v[2]-v[3]+v[4] then
                            Error("noncommuting gain program");
                        fi;
                        checks:=checks+1;
                    od;
                od;
            od;
        od;
    od;
    Print("generated gain definitions checked ",checks,"\n");
end;
ACTestGainMethods();

# A simultaneous goal and a future-sensitive, ordered reader share
# refinement code. The latter needs two rounds of counterexamples.
ACFoldBit := function(b)
    if b then return 1; fi;
    return 0;
end;

ACTestFoldMethods := function()
    local raw,gen,machine,word,point,folded,direct,mask,columns,
          permits,k,n,index,count,pair,output,values,expected,acts,reader;
    raw:=ACGoalObservation();
    gen:=ACGenerateSetFold(3,raw);
    if Length(gen.program.read)<>3 or Length(gen.projection)<>8 or
       Length(gen.splits)<>0 then Error("unexpected goal quotient"); fi;
    count:=0;
    for n in [1..5] do
        columns:=TransposedMat(Tuples([1..3],n));
        for k in [1..3] do
            permits:=List([1..Length(columns[1])],i->1+ACFoldBit(i mod k<>0));
            folded:=ACJointGoalStatus(ACPublishedGoalFold,Length(permits),permits,columns);
            direct:=ACObserveGoalStatus(Length(permits),permits,columns);
            if folded.answer<>direct then Error("unbound observation"); fi;
            count:=count+Length(permits);
        od;
    od;
    # Later columns may be skipped for classification only. The irreducible
    # core is always reconstructed at the input indices, also after withdrawal.
    for columns in [[[1,1,3],[1,3,1],[3,1,1]], [[1,3,1],[3,1,1]], [[1,3,1],[1,3,1],[3,1,3]]] do
        for mask in Tuples([1,2],3) do
            folded:=ACJointGoalStatus(ACPublishedGoalFold,3,mask,columns);
            if folded.answer<>ACObserveGoalStatus(3,mask,columns) then Error("changed core"); fi;
            count:=count+1;
        od;
    od;
    output:=[1,1,1,2,2];
    acts:=[[2,3,4,4,5],[1,1,1,1,1],[2,3,4,4,5]];
    machine:=ACGenerateFold(output,acts,1);
    if Length(machine.program.read)<>4 or Length(machine.splits)<2 or
       Length(machine.program.successors)<>2 or ForAny(machine.program.terminal,x->x) then
        Error("missing delayed split or invented terminal");
    fi;
    for word in Tuples([1..3],6) do
        point:=1;
        for index in word do point:=acts[index][point]; od;
        reader:=ACFoldRows(machine.program,[1],List(word,x->[x]));
        if reader.values<>[output[point]] then Error("incorrect generated transition"); fi;
        count:=count+1;
    od;
    # Conflict and unknown are two observations. A joint-goal reader
    # may not be borrowed to hide an unknown participation in this task.
    values:=List(Set(Combinations([1..3])),s->1+ACFoldBit(1 in s and 3 in s)+2*ACFoldBit(2 in s));
    pair:=ACGenerateSetFold(3,values);
    for word in Tuples([1..3],4) do
        expected:=1+ACFoldBit(1 in word and 3 in word)+2*ACFoldBit(2 in word);
        if ACFoldRows(pair.program,[1],List(word,x->[x])).values<>[expected] then
            Error("lost independent observations");
        fi;
        count:=count+1;
    od;
    Print("finite generated readers checked ",count,"\n");
end;
ACTestFoldMethods();

ACTestSectionsOnPoints := function()
    local width,ports,plan,labels,active,i,stored,projections;
    stored:=StringFile(Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"sections.proof"));
    if ACReleaseSections(stored)<>ACPublishedSections or not IsEmpty(ACReleaseSections("0\n")) then
        Error("wrong section release");
    fi;
    projections:=0;
    for width in [1..4] do
        for ports in [[1],[width,1],[1,1,width],[1..width]] do
            plan:=ACGenerateSections(width,ports);
            for labels in [[],[1..width],Reversed([1..width]),[1,1,width,1,width]] do
                active:=List([1..Length(labels)],i->7*i+2);
                if ACConstructLabelFibres(active,labels,width,ports)<>ACRunSections(plan,active,labels)
                    or ACLabelFibres(active,labels,width,ports)<>ACRunSections(plan,active,labels) then
                    Error("changed order or multiplicity of finite pullback");
                fi;
                projections:=projections+1;
            od;
        od;
    od;
    if ACJoinSupport(4,[4,6,2,1])<>[1,2,4,4,3,1] or ACJoinSupport(1,[2])<>[] then
        Error("bad inverse occurrence after rebinding");
    fi;
    Print("point pullbacks checked ",projections," including withdrawals\n");
end;
ACTestSectionsOnPoints();

# Compare the signed update of every node with direct enumeration of
# unordered pairs, including rollback, alias splitting and reordering.
ACTestGainWindow := function()
    local bitrows,g,c,a,columns,windows,rev,n,keep,v,aliases,order,out,
          expected,direct,trials,answer,deferred,test;
    if ACGainDifferences=fail or ACGainDifferencePlan(ACPublishedGain,fail)<>fail then
        Error("unrelated gain plan");
    fi;
    direct:=function(group,answer,col)
        local count,i,j;
        count:=0;
        for i in [1..Length(answer)] do
            for j in [1..i-1] do
                if group[i]=group[j] and col[i]<>col[j] and answer[i]<>answer[j] then
                    count:=count+1;
                fi;
            od;
        od;
        return count;
    end;
    trials:=0;
    bitrows:=Tuples([1,2],4);
    for g in bitrows do for c in bitrows do for a in bitrows do
        windows:=[]; deferred:=[]; rev:=0; keep:=0;
        columns:=[c,[1,1,2,1]];
        for n in [2,3,4,2,4] do
            rev:=rev+1;
            keep:=Minimum(n,keep);
            if rev=1 then order:=[0,0];
            else order:=[2,1]; columns:=Reversed(columns); fi;
            aliases:=[2,1,2];
            v:=Concatenation(List(columns,row->row{[keep+1..n]}));
            out:=ACGainWindow(windows,n,[1,rev,keep,2],order,
                g{[keep+1..n]},a{[keep+1..n]},v,aliases);
            test:=ACGainWindow(deferred,n,[1,rev,keep,2,4],order,
                g{[keep+1..n]},a{[keep+1..n]},v,aliases);
            if out<>Concatenation(test{[1..6]},[test[10]],
                    PositionsProperty(aliases,k->k in test{[11..Length(test)]})) or
               not ForAll(test{[7..9]},k->k>=0) or test[7]>test[5] or test[9]>test[6] then
                Error("forced gain or charge mismatch");
            fi;
            answer:=a{[1..n]};
            expected:=List(columns{aliases},col->direct(g,answer,col));
            if out{[7..Length(out)]}<>Concatenation([Maximum(expected)],Positions(expected,Maximum(expected))) or
               List(windows[1].columns,r->windows[1].base+r.weight){aliases}<>expected or
               List(deferred[1].columns,r->deferred[1].base+r.weight){aliases}<>expected then
                Error("incremental pair mismatch");
            fi;
            keep:=n; trials:=trials+1;
        od;
    od; od; od;
    # Duplicate definitions split, one column stays unchanged. Removal of
    # an interior source replays only the suffix with new labels.
    windows:=[];
    out:=ACGainWindow(windows,2,[1,1,0,1],[0],[1,1],[1,2],[1,2],[1,1]);
    if out<>[1,0,1,0,4,0,1,1,2] then Error("lost aliases"); fi;
    out:=ACGainWindow(windows,3,[1,2,2,2],[1,0],[1],[2],[1,1,2,2],[2,1,2]);
    if out<>[2,2,2,1,5,0,2,1,3] then Error("bad alias split"); fi;
    out:=ACGainWindow(windows,2,[1,3,1,2],[1,2],[1],[2],[1,2],[1,2]);
    if out<>[3,1,2,2,3,6,1,2] then Error("residual included a missing source"); fi;
    Print("incremental gain revisions checked ",trials," plus 3 split and withdrawal cases\n");
end;
ACTestGainWindow();

# The test first sees one group requiring two readings and a dormant
# group. Only an actual disagreement may force a dormant prefix. A
# split alias is built from its full observations, even in that round.
ACTestGainDemandRows := function()
    local w,out;
    if ACGainDifferences.demand=fail or ACGainDifferences.demand.active<>[2] or
       ACGainColumnDemand([0,1,1,0,0,0,0,0])<>fail or
       ACGainColumnDemand([0,1,0,0,0,0,0,1])<>fail or
       ACGainColumnDemand([1,1,1,1,1,1,1,1])<>fail then
        Error("unproved projection");
    fi;
    w:=[];
    out:=ACGainWindow(w,4,[1,1,0,2,4],[0,0],[1,1,2,2],[1,2,1,1],
        [1,2,1,2,1,1,2,2],[1,2,1]);
    if out<>[1,0,2,0,12,0,4,0,0,1,1] then Error("cold gain projection"); fi;
    out:=ACGainWindow(w,5,[1,2,4,2,4],[1,2],[2],[1],[3,1],[1,2,1]);
    if out<>[2,4,2,2,3,0,2,0,0,1,1] then Error("constant answer forced"); fi;
    out:=ACGainWindow(w,6,[1,3,5,3,4],[1,2,0],[2],[2],
        [3,1,1,2,1,2,1,3],[2,1,3,1]);
    if out<>[3,5,3,2,9,0,0,6,0,4,3] then Error("incomplete activation"); fi;
    # Remove a conflicting suffix. A never-used group in the discarded
    # suffix must not be subtracted from any active histogram.
    out:=ACGainWindow(w,4,[1,4,3,2,4],[1,2],[3],[1],[1,1],[1,2]);
    if out<>[4,3,2,2,3,9,2,0,0,1,1] then Error("stale activated suffix"); fi;
    out:=ACGainWindow(w,4,[1,5,3,2,4],[1,2],[2],[2],[2,1],[1,2]);
    if out<>[5,3,2,2,3,3,0,0,2,2,1] then Error("subtracted sleeping column"); fi;
    Print("deferred gain groups checked 20480, restoration, split and edits checked\n");
end;
ACTestGainDemandRows();

ACTestGainExtension := function()
    local m,values,p,common,x,enabled,out,w,activation;
    # Test every possible support of an integer pair predicate. With two
    # visible coordinates and an unobserved column this producer can carry
    # scores only for a single "equal key, unequal value" projection.
    for m in [0..255] do
        values:=List([0..7],i->(-1)^i*(QuoInt(m,2^i) mod 2));
        common:=[];
        for x in [0,1,4,5] do
            if values[x+1]<>0 or values[x+3]<>0 then Add(common,x); fi;
        od;
        p:=ACGainExtension(values);
        enabled:=common=[1] or common=[4];
        if (p<>fail)<>enabled or (enabled and
            (IsMutable(p) or (p.key=1)<>(common=[1]) or p.key+p.value<>3)) then
            Error("unjustified extension guard");
        fi;
    od;
    activation:=StringFile(Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"extension.proof"));
    if ACPublishedExtension=fail or ACPublishedExtension.key<>1 or
       ACReleaseExtension("0\n",ACGainDifferences,ACPublishedPairs,ACPairReceipts)<>fail or
       ACReleaseExtension(activation,fail,ACPublishedPairs,ACPairReceipts)<>fail or
       ACReleaseExtension(activation,ACGainDifferences,fail,ACPairReceipts)<>fail or
       ACReleaseExtension(activation,ACGainDifferences,ACPublishedPairs,"0\n")<>fail then
        Error("unbound extension method");
    fi;
    w:=[];
    out:=ACGainWindow(w,4,[1,1,0,2,12],[0,0],[1,1,2,2],[1,2,1,1],
        [1,2,1,2,1,1,2,2],[1,2,1]);
    if out<>[1,0,2,0,12,0,4,0,0,1,1,1] then Error("missing extension program"); fi;
    out:=ACGainWindow(w,6,[1,2,4,2,15],[1,2],[2,2],[1,2],[3,3,1,1],[1,2,1]);
    if out[2]<>4 or out[8]<>4 or out[10]<>1 or Length(w[1].columns[1].keys)<>6 then
        Error("lost a previously unpaid suffix");
    fi;
    Print("finite extension predicates checked 256 plus withdrawal and late settlement\n");
end;
ACTestGainExtension();
