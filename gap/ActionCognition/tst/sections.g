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

ACTestFinalEnvelope:=function()
    local header,sources,claim,goal,writes,rows,promoted,result,total,
        visible,assigned,expected,code,bad,item,i;
    header:=[0,2,0,1,0,0,1];
    sources:=[[1,17,31,51,0,0,0],[1,19,33,59,0,0,0]];
    claim:=[3,17,31,51,1,2,0];
    total:=0;
    for visible in Tuples([0,1],2) do
        for assigned in Tuples([0..2],2) do
            writes:=[]; expected:=[];
            for i in [1..2] do
                if assigned[i]>0 then Add(writes,[2,i,0,1,assigned[i]+1,0,0]); fi;
                if visible[i]=0 then code:=1;
                elif i=2 then code:=3*ACDecisionBit(assigned[i]>0);
                elif assigned[i]=0 then code:=2;
                elif assigned[i]=1 then code:=0;
                else code:=3; fi;
                Add(expected,code);
            od;
            header[3]:=Length(writes);
            goal:=[[4,1,0,1,2,visible[1],1],[4,2,0,1,1,visible[2],1]];
            rows:=Concatenation([header],sources,writes,[claim],goal);
            result:=ACTransaction(fail,7,rows);
            if expected=[0,0] then
                if result<>[7,1,0,0,0] then Error("lost mixed goal"); fi;
            elif result<>Concatenation([7,2,1,2],expected) then
                Error("invalid mixed decision");
            fi;
            total:=total+1;
        od;
    od;
    promoted:=Concatenation([[0,2,0,1,1,0,1]],sources,[[3,21,53,63,2,1,0],[4,3,1,2,3,1,1]]);
    if ACTransaction(fail,7,promoted)<>[7,3,2,1,2,2] then Error("lost baseline"); fi;
    for item in [[1,5,0],[1,6,1],[2,5,1],[3,2,17],[4,7,1],[5,7,2],[5,5,2],[4,2,19]] do
        bad:=StructuralCopy(promoted); bad[item[1]][item[2]]:=item[3];
        if ACTransaction(fail,7,bad)[1]<>0 then Error("escaped final authorization"); fi;
    od;
    if ACTransaction(fail,7,[[0,0,0,0,0,0,1]])<>[7,1,0] then Error("lost empty round"); fi;
    Print("final endpoint decisions checked ",total," mixed and 10 boundary cases\n");
end;
ACTestFinalEnvelope();

# Equal root images need not have equal program families. A coarsening
# available to the second family must not delete the first or the third.
ACTestQuotientOrder := function()
    local cols,y,reply,outputs;
    cols:=[[1..6],[1,1,2,2,3,4],[1,2,1,2,3,3],[1,1,1,1,2,2]];
    y:=cols[4];
    reply:=ACQuotientFrontier(cols,y,[[1,2,3,2],[1,4],[1]],[[1]]);
    outputs:=reply{[7..Length(reply)]};
    if reply[2]<>2 or reply{[3,4,6]}<>[4,1,4] or outputs<>
        [1,2,1,2,1,1,4,3, 1,1,1,3,2, 1,1,2,2,1, 1,1,3,1,1] then
        Error("lost an incomparable quotient family ",reply);
    fi;
    reply:=ACQuotientFrontier(cols,y,[[1,2,3,4]],[[1]]);
    if reply[6]<>1 or reply{[7..Length(reply)]}<>[1,1,1,4,1] then
        Error("failed to reach the common strict quotient ",reply);
    fi;
    # Both intermediate partitions are immediate parents of the same
    # result, only the second family has a direct root-to-terminal edge.
    reply:=ACQuotientFrontier(cols,y,[[1,2,3,4,2],[1,4],[1]],[[1]],2);
    if reply[7]<>5 or Set(List([0..4],i->reply{[8+i*3..10+i*3]}))<>
        [[1,1,2],[1,1,3],[1,2,4],[1,3,4],[2,1,4]] then
        Error("unwitnessed shortcut or lost cover ",reply);
    fi;
    Print("incomparable quotients and independent families checked\n");
end;

ACTestQuotientOrder();

# Decode the dictionary independently and compare every integer, including
# the edge order, alias positions and ranks, with the expanded audit.
ACTestQuotientVectors := function()
    local restore,compare,cols,y,pattern,families,orders,size,count;
    restore:=function(wire)
        local p,k,vectors,i,n,out,seen,width,j,id;
        p:=8+3*wire[7];
        out:=wire{[1..p-1]};
        k:=wire[p]; p:=p+1;
        if k<0 then Error("negative quotient vector count"); fi;
        vectors:=[];
        for i in [1..k] do
            n:=wire[p];
            if n<1 then Error("empty quotient vector"); fi;
            Add(vectors,wire{[p..p+3*n]});
            p:=p+3*n+1;
        od;
        if Length(Set(vectors))<>k then Error("repeated quotient vector"); fi;
        seen:=0;
        for i in [1..wire[6]] do
            width:=wire[p]; p:=p+1;
            Add(out,width);
            for j in [1..width] do
                id:=wire[p]; p:=p+1;
                if id<1 or id>seen+1 or id>k then Error("wrong quotient vector order"); fi;
                seen:=Maximum(seen,id);
                Append(out,vectors[id]);
            od;
        od;
        if seen<>k or p<>Length(wire)+1 then Error("unconsumed quotient vector"); fi;
        return out;
    end;
    count:=0;
    compare:=function(columns,answers,groups,seeds)
        local expanded,compact;
        expanded:=ACQuotientFrontier(columns,answers,groups,seeds,2);
        compact:=ACQuotientFrontier(columns,answers,groups,seeds,3);
        if restore(compact)<>expanded then Error("different audited quotient path"); fi;
        count:=count+1;
        return [Length(expanded),Length(compact),compact[8+3*compact[7]]];
    end;
    # Different families for the same image, ordered aliases, shared covers
    # and non-terminal subproducts which must not populate the dictionary.
    cols:=[[1..6],[1,1,2,2,3,4],[1,2,1,2,3,3],[1,1,1,1,2,2]];
    for pattern in Tuples([2,3,4],3) do
        families:=[Concatenation([1],pattern),[1,2,3,4,2],[1,4],[1]];
        compare(cols,cols[4],families,[[1]]);
    od;
    # Equal images and ranks reached from different roots are not aliases
    # of the same family. Number the later family first if it is used first.
    size:=compare(cols,cols[4],[[2,4],[3,4],[4]],[[4],[3],[2]]);
    if size[3]<>3 then Error("unrelated quotient origins merged"); fi;
    compare(cols,cols[4],[[1]],[]);
    compare(cols,[1,1,1,1,1,1],[],[[]]);
    # Even with the same root and terminal image the other coordinate
    # can make different families eligible for a strict coarsening.
    cols:=[[1,1,2,2,3,3,4,4],[1,1,1,1,2,2,2,2],[1,1,2,2,1,1,2,2],
           [1,2,1,2,1,2,1,2],[1,2,2,1,2,1,1,2]];
    y:=[1,2,1,2,2,1,2,1];
    size:=compare(cols,y,[[1],[1,2],[1,3],[4],[5]],[[1,4],[1,5]]);
    if size[3]<>6 then Error("changed conditional quotient family"); fi;
    cols:=[[1,2,1,2,3,4,3,4],[1,2,3,4,1,2,3,4],
           [1,1,1,1,2,2,2,2],[1,1,2,2,1,1,2,2],[1,2,1,2,1,2,1,2]];
    y:=[1,1,2,2,2,2,1,1];
    compare(cols,y,[[1,3,3,5],[2,4,4,5],[1,5],[2,5]],[[1,2],[2,1]]);
    # All permutations have the same six option vectors, even though
    # aliases name different families and all 720 blocks must survive.
    cols:=List([0..5],i->List([0..63],j->1+QuoInt(j,2^i) mod 2));
    families:=Concatenation(List([1..6],i->List([1..12],j->[i])));
    orders:=PermutationsList([1..6]);
    size:=compare(cols,[1..64],families,orders);
    if size<>[160567,5270,6] then Error("unshared or missing alias vectors ",size); fi;
    Print("ordered quotient vector dictionaries checked ",count," including 720 blocks\n");
end;
ACTestQuotientVectors();

ACTestPublicDomain:=function()
    local input, shape, raw, ring;
    if ACPublicDomain([5,2,1,7],[1,4,1,0,0,0,0],[],[],[],[])<>[-5,-2,-1,-7] then
        Error("changed public permissions");
    fi;
    ring:=[1,1,1,1,0,1,1,1,1];
    shape:=ACFrameSections(3,3,ring,1);
    if shape.count<>2 or shape.outlines<>[2,1] or shape.visible<>[3,4] then
        Error("incorrect surround or midpoint tie");
    fi;
    input:=[0,0,0,0];
    raw:=ACPublicDomain([7,6,3],[1,4,1,0,2,2,2],input,[1,1],[1,2],[3,2]);
    if raw<>[1,1,0,4,-7,1,2,-3,1,0,2,1,2,2,3,2,3,0,1,2,2,3,0] then
        Error("lost a required command, optional drop or excess");
    fi;
    if ACPublicDomain([6],[1,4,0,0,0,0,0],input,[],[],[])<>[1,0,0,0,1,0,0,0,0,1,0] then
        Error("unlicensed optional position");
    fi;
    input:=[[[6,5,1],0,[1],[],[1],[1]],[[6,1,1],0,[2],[],[2],[2,2]]];
    raw:=[[5,1,2,3],[1,1,2,3]];
    if ACAdjacentDecision(input,raw,[],[],[6,0,1],0,0,[])<>[2,1,1,0,0,0,0,0,0,2] then
        Error("lost the decision without distinction");
    fi;
    if ACAdjacentDecision(input,raw,[[2,4,-1,-1]],[],[6,0,1],1,0,[])<>[1,0,0,0,0,0,0,0,0] then
        Error("granted control for a shared target");
    fi;
    input[1][4]:=[1];
    if ACAdjacentDecision(input,raw,[[1,6,5,1]],[],[6,0,1],1,0,[])<>[1,0,0,1,1,0,0,0,0,1] then
        Error("duplicate evidence displaced a confirmed target");
    fi;
    if ACPublicTasks([6,2],[0,1,0,0,0,1,1,1,1,1,1,1,1,1,1,0])<>
        [0,0,-17,0,0,0,0,-6,0,0,0,0,16] then Error("confirmation suppressed other tasks"); fi;
    if ACPublicTasks([1,2],[0,1,1,0,0,0,1,1,1,1,1,1,1,1,1,1])<>
        [-3,17,0,0,17,17,17,-3,0,0,0,0,0] then Error("changed continuation eligibility"); fi;
    if ACPublicSources(0,[[6,31,31],[1,0,32],[6,0,31],[6,30,30],[6,0,31],[6,30,31]],0)
        <>[-1,1,1,0,1,1] then Error("lost catalogue owner"); fi;
    if ACPublicSources(6,[[1,5,1,1,0,0,0,42],[2,6,1,1,0,0,0,42],[5,0,-1,1,1,1,42,0]],1)
        <>[1,1,-3,-4,-1] then Error("premature public proof"); fi;
    if ACProofPorts(4,[[1,1,0],[2,1,1],[3,1,0],[3,1,1],[3,2,1]])<>[0,1,1,1] then
        Error("crossed source obligations");
    fi;
    if ACPublicSupport([[3],[2]],2,0,[[1,1,2],[2,1,2],[2,2,1]],[],1)<>[2,2,1,2,1,1] then
        Error("joint support lost a port");
    fi;
    if ACPublicSupport([[2],[1],[3]],2,3,
        [[1,1,1],[1,2,3],[2,2,3],[3,1,1]],
        [[1,1,2,1,0],[2,1,0,-1,1],[3,2,0,-1,0]],0)<>[2,1,2,3,-2,3,0] then
        Error("unresolved total hid a public counterexample");
    fi;
    if ACPublicSupport([[1],[2]],1,1,[[1,1,1],[2,1,1]],
        [[1,1,0,-1,1]],1)<>[0,1,2,0,0] then Error("public coverage gap"); fi;
    if ACPublicRanking([6,2],[-1,5,0,0,0,0,0],[
        [6,0,0,1,1,0,0],[2,1,1,0,0,1,1],[2,1,1,0,0,0,1],
        [6,0,1,0,0,0,0],[6,1,0,1,0,0,0]])<>
        [2,0,2,3,0,3,4,1,0,1,2,1,5,4,0] then Error("public rank or explanation"); fi;
    if ACPublicRanking([6,2],[-1,3,1,1,1,0,0],[
        [6,0,0,1,1,0,0],[2,1,1,0,0,0,1],[6,1,0,1,0,0,0]])<>
        [2,1,0,1,3,1,3,5,0] then Error("public click history"); fi;
    if ACPublicRanking([6,2],[-2,3,0,0,0,0,0],[
        [6,2,0],[2,1,0],[6,1,0]])<>[2,0,0,3,0,0,1,0,0] then Error("public supplement"); fi;
    Print("public domains checked 4 including protected overflow\n");
end;
ACTestPublicDomain();

ACTestJointBinding:=function()
    local f,r,make,answer,expected;
    make:=rows->rec(guard:=1,kind:=1,closed:=1,rows:=rows,query:=[]);
    f:=make([[[1,2,1]],[[1,1,2]],[[1,1,3]]]);
    r:=make([[[1,1,4],[2,3,5]],[[1,2,6],[2,2,7]],[[1,4,8]]]);
    answer:=ACJointBindings([f,r],[[1,2]],[99,1,1,1],[[]],[],[1,2]);
    expected:=[0,2,1,9,5,0,0,3,1,2,4,5,0,0];
    if answer<>expected then Error("invalid binding image ",answer); fi;
    answer:=ACJointBindings([f,r],[],[5,1,1,1],[[]],[],[1,2]);
    if answer<>[2,2,0,5,4,1,3,4,1,2,6,7,2,1,1,1,2,1,2,6,7] then
        Error("invalid logical frontier ",answer);
    fi;
    if ACJointBindings([f,make([[[1,0,4]]])],[],[99,1,1,1],[[]],[],[])[3]<>0 then
        Error("null identity certified a refutation");
    fi;
    if ACJointBindings([f],[],[99,1,1,1],[[]],[],[1,2])<>[4,1,0,3,3,0,0,2,0,0,0] then
        Error("missing required role acquired permission");
    fi;
    Print("joint binding fibres checked 4 including sparse budget and null\n");
end;
ACTestJointBinding();

# The last column is a posting-list identity, not a member identity.
# The common event, prefix, command and role must all agree before the
# corresponding parent programs become candidates for joint compilation.
ACTestJointParents:=function()
    local make,edges,left,right,answer,shared,expected,required;
    edges:=function(ids,col,posting)
        local row;
        row:=List([1..4],i->[i,ids[i],i]);
        Add(row,[col,posting,posting]);
        return row;
    end;
    make:=rows->rec(guard:=1,kind:=1,closed:=1,rows:=rows,query:=[]);
    required:=[1..6];
    left:=make([edges([1,1,1,1],5,51)]);
    for shared in Tuples([0,1,2],4) do
        right:=make([edges(shared,6,61)]);
        answer:=ACJointBindings([left,right],[],[99,1,1,1],[[]],[],required);
        if 0 in shared then expected:=2;
        elif 2 in shared then expected:=1;
        else expected:=3; fi;
        if answer[8]<>expected then Error("wrong witness status ",shared,answer); fi;
    od;
    left:=make([edges([1,1,1,1],5,51),edges([1,1,1,1],5,52)]);
    right:=make([edges([1,1,1,1],6,61)]);
    answer:=ACJointBindings([left,right],[],[99,1,1,1],[[]],[],required);
    if answer[8]<>5 or answer[9]<>2 or answer[15]<>51 or answer[22]<>52 then
        Error("lost alternative parent provenance ",answer);
    fi;
    Print("joint parent bindings checked 81 and two distinct suppliers\n");
end;
ACTestJointParents();

ACTestBoundary := function()
    local span,parts,shape,p,raw;
    span:=ACWireComponents(2,1,[[1,1],[2,1]]);
    parts:=[[1,[1,1]],[2,[2]]];
    if ACWireReason(span,parts,[[3,[1,2]]])<>0
      or ACWireReason(span,parts,[[3,[1]]])<>5
      or ACWireReason(span,[[4,[]],parts[2]],[[3,[1,2]]])<>3
      or ACWireReason(span,[parts[2],parts[2]],[[3,[1,2]]])<>4
      or ACWireReason(ACWireComponents(2,2,[[1,1],[1,2],[2,2]]),parts,parts)<>6 then
        Error("lost typed partition or empty link");
    fi;
    shape:=[[1,1,6,9,2],[3,[1,2]],[[582,583]]];
    p:=[[1,1,1,1,0,2,0,3,2,2],parts,[[1,3],[2,3]]];
    raw:=ACProgramClicks([shape],[p],true);
    if raw{[1,14,15,16]}<>[1,1,7,9] or Sum(raw{[2..13]})<>0 then
        Error("lost rescaled click");
    fi;
    if ACProgramClicks([shape],[p],false)[8]<>1 then Error("illegal click"); fi;
    Print("program boundaries checked 7\n");
end;
ACTestBoundary();

ACTestBindingPreimages:=function()
    local columns,patterns,bound,image,permitted,expected,got,count;
    columns:=[[0,[[0,7],[1,8],[2,9]]],[1,[[7,2],[8,2],[9,1]]]];
    patterns:=[[[0,0,2,0],[1,0,2,2]],[[0,0,2,0],[1,0,2,2],[1,0,7,1]],
               [[0,0,2,0],[1,0,2,2],[1,0,9,1]],[[0,0,1,2],[1,0,2,2]]];
    bound:=ACBindingPreimages(columns,patterns);
    if bound<>[[[0,0,[2]],[1,0,[0,1]]],[[0,0,[2]],[1,0,[0]]],
                [[0,0,[2]],[1,0,[]]],[[0,0,[2]],[1,0,[0,1]]]] then
        Error("lost same-site constraints or crossed a map");
    fi;
    count:=0;
    for image in Tuples([0,1,2],4) do
        for permitted in Tuples([false,true],4) do
            expected:=Filtered([1..3],i->permitted[i] and image[i]=2 and image[i+1] in [0,1]);
            got:=ACRebind(1,4,image,[bound[1]],fail,permitted);
            if got[4]<>Length(expected) or got{[5..Length(got)]}<>Flat(List(expected,i->[i-1,0])) then
                Error("wrong projected role domain");
            fi;
            if ACRebind(1,4,image,[bound[3]],fail,permitted)[4]<>0 then Error("inconsistent role"); fi;
            count:=count+1;
        od;
    od;
    Print("Projected member domains: ",count,"\n");
end;
ACTestBindingPreimages();

# Same support under all seven history coordinates. Repetition is evidence
# from distinct segments, never a new label or a separate control right.
ACTestObservedRestriction := function()
    local mask,rows,answer,i,a,b,k,count,h,expected,choice;
    count:=0;
    for mask in [0..127] do
        h:=[-2,8,mask,9,0,2,0];
        rows:=List([0..7],i->Concatenation([1,i+1],List([1..7],k->ACDecisionBit(k=i))));
        answer:=ACObservedRestriction(h,rows,[0,0,0,0,0,0,0],[]);
        expected:=[1];
        for k in [1..7] do
            if QuoInt(mask,2^(k-1)) mod 2=0 then Add(expected,k+1); fi;
        od;
        if answer<>Concatenation([4-ACDecisionBit(mask=127),1,0],expected) then
            Error("lost or invented process occurrence");
        fi;
        count:=count+1;
    od;
    for a in [1,2] do
        for b in [1,2] do
            for k in [2,3] do
                for i in Tuples([0,1,2],3) do
                    choice:=0;
                    if a=1 and b=2 and k=3 and 0 in i then choice:=1+Position(i,0); fi;
                    if a<>1 then expected:=2;
                    elif b=2 then expected:=4; else expected:=3; fi;
                    answer:=ACObservedRestriction([-2,2,0,k,4,2,0],[[1,1],[a,b]],[],Concatenation([2],i));
                    if answer<>[expected,ACDecisionBit(k<>b),choice,1,2] then Error("false repeat"); fi;
                    count:=count+1;
                od;
            od;
        od;
    od;
    if ACObservedRestriction([-2,1,1,1,0,2,0],[[1,1,1,0,0,0,0,0,0]],
                [0,0,0,0,0,0,0],[])<>[1,0,0] then Error("wrong unseen cell"); fi;
    Print("Observed process restrictions checked ",count+1,"\n");
end;
ACTestObservedRestriction();
