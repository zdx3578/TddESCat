# One state per native session. Values identifying events, payloads and
# qualifications are lossless positive integers on the wire; 0 is absent.
# No command can become eligible due to a lost acknowledgement or restart.
# BEGIN generated from gap/ActionCognition/protocol.tsv
BindGlobal("ACTransactionWidths",[11,14,7,8,11,10,7,4,5,3,2,9,13,9,3,9,3,17,6,8,9,14,7,3,10,11,13,6,4,3,5]);
# END generated protocol

ACCommandShape := function(cmd)
    if cmd[1]=6 then return Minimum(cmd{[2,3]})>=0 and Maximum(cmd{[2,3]})<64; fi;
    return cmd[1] in [0..7] and cmd{[2,3]}=[-1,-1];
end;

# kind, subject, frozen version, current version, counts, excluded reads.
# The first three fields identify a right; the others are witnesses for its
# continued use or removal. A stale right cannot return with a new witness.
ACRightChange := function(rows)
    local i,r,firstBad;
    if rows=[[0,0,0,0,0,0,0]] then return 0; fi;
    firstBad:=0;
    for i in [1..Length(rows)] do
        r:=rows[i];
        if not r[1] in [1..5] or (r[1] in [4,5] and r[2]<>1) or Minimum(r{[2,3]})<=0 or Minimum(r{[4..7]})<0 or
           (r[1]<>3 and r{[5..7]}<>[0,0,0]) or (r[1]<>2 and r[4]=0) then
            return fail;
        fi;
        if firstBad=0 and (r[3]<>r[4] or r[5]<>r[6] or r[7]>0) then firstBad:=i; fi;
    od;
    return firstBad;
end;

# Row: slot, previous event and response, decision and prediction,
# (action,x,y), completion, observed event and response.
# Special actions -1 and 8 mark a local rejection and the opened card.
ACConsumeCommand := function(t,r)
    local a;
    if r[1]<>t.slot or r[2]<>t.before or r[3]<>t.reply or t.phase=5 then return false; fi;
    a:=r[6];
    if r[9]=0 then
        t.phase:=5;
        return true;
    elif r[9]=2 then
        if t.slot=1 or r{[4..8]}<>[0,0,-1,-1,-1] or r{[10,11]}<>[0,0] then return false; fi;
    elif r[9]<>1 then return false;
    elif a=8 then
        if t.slot<>1 or r{[4..8]}<>[0,0,8,-1,-1] or r{[10,11]}<>[0,0] then return false; fi;
    else
        if t.slot=1 or not ACCommandShape(r{[6..8]}) or
           (a=0 and r{[4,5]}<>[0,0]) or (a>0 and Minimum(r{[2..5]})<=0) or
           Minimum(r{[10,11]})<=0 or r[10] in t.events then return false; fi;
        t.before:=r[10]; t.reply:=r[11]; AddSet(t.events,t.before);
        t.sent:=t.sent+1;
        if a>0 then t.ordinary:=t.ordinary+1; fi;
    fi;
    t.slot:=t.slot+1;
    t.phase:=1; t.withdrawn:=[]; t.lost:=[]; t.screened:=[];
    return true;
end;

# Resolve the actual final endpoint, the credited claims and the untouched
# alternatives together. The host cannot supply a count of failed obligations.
# Tags 0..4 encode the frame, admitted sources, writes, claims and targets.
# Answers are commit (1), retry (2), restore the unpromoted base (3).
ACRemainingSuppliers := function(rows)
    local h,n,m,k,base,used,active,live,writes,goals,owners,
          claimed,r,i,j,p,q,codes,at,failed,retry,retained;
    h:=rows[1];
    if h[1]<>0 or h[7]<>1 or Minimum(h)<0 or Maximum(h{[5,6]})>1 or
       h[3]>4096 or Length(rows)<1+h[2]+h[3]+2*h[4] then return [0,1,15]; fi;
    n:=h[2]; m:=h[3]; k:=h[4]; base:=h[5]; used:=h[6];
    live:=NewDictionary(0,true);
    active:=[];
    for i in [1..n] do
        r:=rows[i+1];
        if r[1]<>1 or Minimum(r{[2..4]})<=0 or r{[5..7]}<>[0,0,0] or
           LookupDictionary(live,r[2])<>fail then return [0,i+1,16]; fi;
        AddDictionary(live,r[2],i);
        Add(active,r{[2..4]});
    od;
    writes:=[];
    for i in [n+2..n+m+1] do
        r:=rows[i];
        if r[1]<>2 or r{[6,7]}<>[0,0] then return [0,i,17]; fi;
        Add(writes,r{[2..5]});
    od;
    p:=n+m+2; claimed:=NewDictionary(0,true);
    goals:=[]; owners:=[]; retry:=false;
    for j in [1..k] do
        if p>Length(rows) then return [0,p,18]; fi;
        r:=rows[p];
        if r[1]<>3 or Minimum(r{[2..4]})<=0 or not r[5] in [1,2] or
           r[6]<1 or r[6]>4096 or p+r[6]>Length(rows) or r[7]<>0 or
           LookupDictionary(claimed,r[2])<>fail then return [0,p,19]; fi;
        AddDictionary(claimed,r[2],true);
        i:=LookupDictionary(live,r[2]);
        if r[5]=1 then
            if i=fail or active[i]<>r{[2..4]} then return [0,p,20]; fi;
        else
            if base<>1 or used<>0 or i<>fail or 0 in owners then return [0,p,21]; fi;
            i:=0;
        fi;
        Add(owners,i);
        q:=rows{[p+1..p+r[6]]};
        if not ForAll(q,t->t[1]=4 and t[7]=j and (i>0 or t[4]<>t[5])) then
            return [0,p,22];
        fi;
        Add(goals,List(q,t->t{[2..6]}));
        p:=p+r[6]+1;
    od;
    if p<>Length(rows)+1 then return [0,p,23]; fi;
    codes:=ACObligations(writes,goals);
    if ForAll(codes,IsZero) then return Concatenation([7,1,0],codes); fi;
    failed:=BlistList([1..n],[]);
    at:=1;
    for j in [1..k] do
        if ForAny([at..at+Length(goals[j])-1],a->codes[a]<>0) then
            if owners[j]=0 then retry:=true; else failed[owners[j]]:=true; fi;
        fi;
        at:=at+Length(goals[j]);
    od;
    retained:=Filtered([1..n],i->not failed[i]);
    return Concatenation([7,2+ACDecisionBit(retry),Length(retained)],retained,codes);
end;

# Negative ordinals introduce a group (supplier, primary, changed).
# Positive ordinals carry (site, predicted colour, observed colour).
# The last frame is common to all claims. A boundary is unknown in all
# groups. An unaffected member cannot compensate for a missed member.
ACObservedGroups := function(rows)
    local g,r,seen,sites,colour,known,primary,changed,selected,answer,hit,headers;
    g:=0; known:=fail; selected:=false; primary:=rows[1][3]; changed:=rows[1][4];
    if primary<0 or not changed in [0,1] or (primary=0 and changed=1) then return [0,0,19]; fi;
    answer:=[8]; sites:=[]; seen:=[]; headers:=[];
    for r in rows do
        if r[1]<0 then
            if r[1]<>-g-1 or r[2]<=0 or r[3]<>primary or r[4]<>changed or
               (g>0 and IsEmpty(seen)) then return [0,g,20]; fi;
            Add(headers,r[2]);
            g:=g+1; seen:=[];
            hit:=ACDecisionBit(r[2]=primary);
            if hit=1 then selected:=true; fi;
            Append(answer,[1,hit,hit*changed]);
        else
            if g=0 or r[1]<>g or r[2]<0 or r[2]>=4096 or r[3]<0 or r[3]>255 or
               r[4]<-1 or r[4]>255 or IsBound(seen[r[2]+1]) then return [0,g,21]; fi;
            if known=fail then known:=r[4]>=0;
            elif known<>(r[4]>=0) then return [0,g,22]; fi;
            colour:=r{[3,4]};
            if IsBound(sites[r[2]+1]) and sites[r[2]+1]<>colour then return [0,g,23]; fi;
            sites[r[2]+1]:=colour;
            seen[r[2]+1]:=true;
            if not known then answer[3*g-1]:=-1;
            elif r[3]<>r[4] then answer[3*g-1]:=0; fi;
        fi;
    od;
    if IsEmpty(seen) or Length(Set(headers))<>g or (primary>0 and not selected) then return [0,g,24]; fi;
    return answer;
end;

# An arbitration can lose more than one scoped grant before any ticket
# exists. Preserve that loss separately from already sealed withdrawals.
ACScreenGrants := function(t,rows)
    local i,r,result,rights;
    if t.phase<>1 then return [0,t.slot,25]; fi;
    rights:=[]; result:=[9,t.slot];
    for i in [1..Length(rows)] do
        r:=rows[i];
        if r[1]<>t.slot or r[2]<>t.before or r[3]<=0 or r[4]<=0 or r[5]<0 or
           [2,r[3],r[4]] in t.lost or [2,r[3],r[4]] in t.screened then
            return [0,t.slot,26];
        fi;
        Add(rights,[2,r[3],r[4]]);
        if r[4]<>r[5] then Add(result,i); fi;
    od;
    if Length(Set(rights))<>Length(rights) then return [0,t.slot,27]; fi;
    for i in result{[3..Length(result)]} do Add(t.screened,rights[i]); od;
    return result;
end;

# A consumer needs all its direct dependencies and one complete alternative
# (if present). A row is (dense consumer, path or 0, provider). Provider 0
# is an outside root, -1 is withdrawn. Every other provider is in the slice.
# Start only from outside support. A cycle cannot be its own witness.
ACGroundedConsumers := function(rows)
    local needed,alternatives,waiting,closed,queue,ready,r,i,j,k;
    needed:=[]; alternatives:=[]; waiting:=[];
    for r in rows do
        i:=r[1]; j:=r[2]; k:=r[3];
        if i=Length(needed)+1 then
            Add(needed,0); Add(alternatives,[]);
        fi;
        if i<1 or i<>Length(needed) or j<Length(alternatives[i]) or
           j>Length(alternatives[i])+1 or k< -1 or k>Length(rows) then return [0,i,29]; fi;
        if j>Length(alternatives[i]) then Add(alternatives[i],0); fi;
        if k<>0 then
            if j=0 then needed[i]:=needed[i]+1;
            else alternatives[i][j]:=alternatives[i][j]+1; fi;
        fi;
        if k>0 then
            if not IsBound(waiting[k]) then waiting[k]:=[]; fi;
            Add(waiting[k],[i,j]);
        fi;
    od;
    if Length(waiting)>Length(needed) then return [0,0,30]; fi;
    ready:=[]; queue:=[]; closed:=[];
    for i in [1..Length(needed)] do
        closed[i]:=IsEmpty(alternatives[i]) or 0 in alternatives[i];
        if not closed[i] then needed[i]:=needed[i]+1; fi;
        if needed[i]=0 then Add(queue,i); fi;
    od;
    while not IsEmpty(queue) do
        k:=Remove(queue); Add(ready,k);
        if not IsBound(waiting[k]) then continue; fi;
        for r in waiting[k] do
            i:=r[1]; j:=r[2];
            if j>0 then
                if closed[i] then continue; fi;
                alternatives[i][j]:=alternatives[i][j]-1;
                if alternatives[i][j]>0 then continue; fi;
                closed[i]:=true;
            fi;
            needed[i]:=needed[i]-1;
            if needed[i]=0 then Add(queue,i); fi;
        od;
    od;
    return Concatenation([10],Set(ready));
end;

# Read one mandatory group (0) or one alternative. This is a pure fold:
# -1 refuted, 0 unknown, 1 supported. A 2 in the result asks for the next
# path only if it can still change the verdict. The common requirement
# bounds the strongest possible answer, even for a perfect remaining path.
ACProofVerdict := function(rows)
    local i,total,common,best,part,k;
    if Length(rows)<2 then return [0,0,31]; fi;
    i:=rows[1][1]; total:=rows[1][2]; common:=rows[2][1]; best:=rows[2][2];
    if i<0 or i>total or not common in [0,1] or not best in [-1,0] or
       (i=0 and [common,best]<>[1,-1]) or (i=1 and best<>-1) or best>=common then
        return [0,0,32];
    fi;
    part:=1;
    if Length(rows)=2 and total=0 then part:=0; fi;
    for k in [3..Length(rows)] do
        if rows[k][1]<>k-2 or not rows[k][2] in [-1..1] then return [0,0,33]; fi;
        part:=Minimum(part,rows[k][2]);
    od;
    if i=0 then common:=part; else best:=Maximum(best,part); fi;
    if total=0 or best>=common then return [11,common]; fi;
    if i=total then return [11,best]; fi;
    return [11,2,common,best];
end;

# Per-owner registration rules. A row contains observations only. No
# command, proof id, or owner is eligible by virtue of a cached rule.
# Output: -1 reject before mutation, 0 retain the exact previous record,
# 1 install subject to the root check, 2 quarantine. The second result bit
# repairs only the separately stored proof vector of a flat checkpoint.
ACRegistration := function(rows)
    local r,damaged;
    if Length(rows)<>1 then return [0,0,34]; fi;
    r:=rows[1];
    if r[1]=3 then
        # Direct posting gap, flat proof gap, alternative schema, empty
        # path, unlisted mandatory input, unlisted path input, extra read,
        # or a separate proof missing from the required inputs.
        if not ForAll(r{[2..9]},x->x in [0,1]) or (r[4]=0 and Sum(r{[5..9]})>0) or
           (r[4]=1 and r[3]=1) then return [0,0,35]; fi;
        damaged:=r[2]=1 or Sum(r{[5..9]})>0;
        if damaged then return [12,2,r[3]]; fi;
        return [12,1,r[3]];
    fi;
    # New or replacing, tombstone, equal origin and watches, relation
    # of direct reads and proof reads to the previous sets, a lost common
    # premise, presence of alternatives and an intact path witness.
    if not r[1] in [1,2] or not ForAll(r{[2,3,4,7,8,9]},x->x in [0,1]) or
       not r[5] in [0..3] or not r[6] in [0..2] or (r[1]=1 and Sum(r{[3..6]})>0) or
       (r[2]=0 and Maximum(r{[5,6]})>=2) or r[9]>r[8] or
       (r[5]=3 and (r[8]=0 or r[6]=2)) then return [0,0,36]; fi;
    if r[1]=2 and r{[3..6]}=[1,1,0,0] then return [12,0,0]; fi;
    if r[8]=1 and (r[7]=1 or r[9]=0) then return [12,-1,0]; fi;
    # Only an actual new input (2) can reopen an invalidated owner.
    # A forgotten owner has no comparison basis. Neither changing the
    # audience nor deleting a failed premise supplies a new observation.
    # A novel reference confined to a broken path (3) has no such power.
    if r[7]=1 or (r[2]=1 and not 2 in r{[5,6]}) then return [12,2,0]; fi;
    return [12,1,0];
end;

# Same-scope receipt settlement. Results 1/2/3 write a grant, refusal
# or withdrawal once. Results 4/5/6 reconstruct that earlier change from a
# sealed receipt; no replay may grant a second time or erase a later loss.
ACControlEvidence := function(rows)
    local r,stored,issued,withdrawn,frozen;
    if Length(rows)<>1 then return [0,0,37]; fi;
    r:=rows[1];
    # Learn, verdict, outside group, proof paths, invalid scope, scope and
    # observed scope, event and observed event, original grant digest and
    # event, refusal/withdrawal event, exact grant frozen before dispatch.
    if not ForAll(r{[1,3,5]},x->x in [0,1]) or not r[2] in [-1..1] or r[4]<0 or
       Minimum(r{[6..9]})<=0 or r[6]<>r[7] or r[8]<>r[9] or
       Minimum(r{[10..13]})<0 then return [0,0,38]; fi;
    stored:=r[10]; issued:=r[11]; withdrawn:=r[12]; frozen:=r[13];
    if (stored=0)<>(issued=0) or (issued>0 and issued=withdrawn) then return [0,0,39]; fi;
    if issued=r[8] then
        if frozen<>0 then return [0,0,40]; fi;
        return [13,4];
    fi;
    if frozen<>0 and frozen<>stored then return [0,0,41]; fi;
    if withdrawn=r[8] then
        if frozen<>stored then return [0,0,42]; fi;
        if stored=0 then return [13,5]; fi;
        return [13,6];
    fi;
    if r[1]=0 or withdrawn>0 then return [13,0]; fi;
    if r[2]=-1 then
        if stored=0 then return [13,2]; fi;
        if frozen=stored then return [13,3]; fi;
    elif stored=0 and r[5]=0 and r[2]=1 and r[3]=1 and r[4]>0 then
        return [13,1];
    fi;
    return [13,0];
end;

# One input row per distinct fact. The transport interns group, proof,
# reader and scope independently. Only a complete, later successor can
# consume a pending fact. Multiple proofs from one group are one vote.
ACScopedFacts := function(rows)
    local r,i,n,j,base,replaced,support,against,proofs,unread,status;
    if rows=[[0,0,0,0,0,0,0,0,0]] then return [14,0,0,0,0,0]; fi;
    n:=Length(rows);
    replaced:=BlistList([1..n],[]);
    for i in [1..n] do
        r:=rows[i];
        # Scope, proof, purpose, reader, sequence, group, eligible, outcome,
        # fact replaced (zero when not a successor).
        if not ForAll(r{[1,2,4]},x->x in [1..n]) or not r[3] in [0..2] or
           r[5]<0 or not r[6] in [0..n] or not r[7] in [0,1] or
           not r[8] in [-1..2] or not r[9] in [0..n] or
           (r[6]=0 and r[7]=1 and r[8] in [-1,1]) then return [0,0,43]; fi;
        j:=r[9];
        if j<>0 then
            base:=rows[j];
            if replaced[j] or base[8]<>2 or base[5]>=r[5] or r[3]=0 or
               base{[1..4]}<>r{[1..4]} then return [0,0,44]; fi;
            replaced[j]:=true;
        fi;
    od;
    support:=[]; against:=[]; proofs:=[]; unread:=[];
    for i in [1..n] do
        if replaced[i] then continue; fi;
        r:=rows[i];
        if r[7]=0 or not r[8] in [-1,1] then Add(unread,i);
        elif r[8]=-1 then Add(against,r[6]);
        else Add(support,r[6]); Add(proofs,r[2]); fi;
    od;
    support:=Set(support); against:=Set(against); proofs:=Set(proofs);
    status:=0;
    if not IsEmpty(support) then status:=1; fi;
    if not IsEmpty(against) then status:=status+2; fi;
    return Concatenation([14,status,Length(support),Length(against),Length(proofs),Length(unread)],
        support,against,proofs,unread);
end;

# Sparse judgments within one sequential experiment. Row zero states
# receipt count and number of versioned contracts. Only actually observed
# columns follow. A missing column on a receipt is unresolved, never a vote.
ACSeriesProof := function(rows)
    local n,m,counts,row,i,c,yes,no,grade,strength,out;
    n:=rows[1][2]; m:=rows[1][3];
    if rows[1][1]<>0 or n<0 or m<0 or n+m>=Length(rows) then return [0,0,45]; fi;
    counts:=List([1..m+1],x->[0,0,0]);
    for i in [2..Length(rows)] do
        row:=rows[i];
        if not row[1] in [0..m] or not row[2] in [1..n] or not row[3] in [-1..1] then
            return [0,0,46];
        fi;
        c:=counts[row[1]+1];
        if row[2]<=c[1] then return [0,0,47]; fi;
        c[1]:=row[2];
        if row[3]=1 then c[2]:=c[2]+1;
        elif row[3]=-1 then c[3]:=c[3]+1; fi;
        if (i<=n+1)<>(row[1]=0) then return [0,0,48]; fi;
    od;
    out:=[15,0,0]; strength:=0;
    for i in [1..m+1] do
        c:=counts[i]; yes:=c[2]; no:=c[3];
        if i>1 and c[1]=0 then return [0,0,49]; fi;
        if no>0 then
            if yes>0 then grade:=6; else grade:=5; fi;
        elif yes>=2 then grade:=4; strength:=3;
        elif yes=1 then grade:=3; strength:=Maximum(strength,2);
        elif n=0 then grade:=1;
        else grade:=2; strength:=Maximum(strength,1); fi;
        Append(out,[grade,yes,no,n-yes-no]);
        if n>0 and yes=n then Add(out,1); else Add(out,0); fi;
    od;
    out[2]:=strength;
    if n>=2 and counts[1][2]=n then out[3]:=1; fi;
    return out;
end;

# The receipt lifecycle may close a study after a negative response.
# Closing it does not license transport. A reproducible whole pair and an
# independently surviving local contract are distinct justifications.
ACStudyStep := function(rows)
    local r,pair,transfer,keep;
    if Length(rows)<>1 then return [0,0,50]; fi;
    r:=rows[1];
    if not r[1] in [-1..1] or not ForAll(r{[2,3,5,7,8,9]},x->x in [0,1]) or
       r[4]<0 or not r[6] in [1..3] or
       (r[6]<>2 and (r[7]=1 or r[9]=1)) then return [0,0,51]; fi;
    if r[1]=1 or (r[1]=-1 and r[2]=1) then
        pair:=0; transfer:=0; keep:=0;
        if r[7]=1 and r[2]=1 and (r[6]<>2 or r[8]=1) then pair:=1; fi;
        if pair=1 or r[9]=1 then transfer:=1; fi;
        if transfer=1 or r[6]=1 then keep:=1; fi;
        return [16,1,pair,transfer,keep];
    fi;
    if r[3]=1 then return [16,2,0,0,0]; fi;
    if r[4]=0 then return [16,3,0,0,0]; fi;
    if r[5]=0 then return [16,4,0,0,0]; fi;
    return [16,5,0,0,0];
end;

# One row per observation: origin event, same input as the latest
# receipt, local projected response (0 unreadable). The second output
# records a genuine disagreement on the same input for the history test.
ACRepeatQuestion := function(rows)
    local n,seed,value,prior,same,another,conflict,i,r;
    n:=Length(rows);
    if rows[1][1]<>1 or rows[n][2]<>1 or
       not ForAll(rows,x->x[1] in [0,1] and x[2] in [0,1] and x[3] in [0..n]) then
        return [0,0,52];
    fi;
    if n=1 then return [17,1,0]; fi;
    seed:=rows[1][3]; value:=rows[n][3];
    if value=0 then return [17,2,0]; fi;
    prior:=false; same:=false; another:=false; conflict:=0;
    for i in [1..n-1] do
        r:=rows[i];
        if r[3]=0 then continue; fi;
        if r[2]=1 then
            prior:=true;
            if r[3]<>value then conflict:=1; fi;
        fi;
        if r[3]=value then
            same:=true;
            if r[1]=0 then another:=true; fi;
        fi;
    od;
    if prior then return [17,0,conflict]; fi;
    if seed=0 then return [17,2,0]; fi;
    if value=seed and not another then return [17,3,0]; fi;
    if same then return [17,0,0]; fi;
    return [17,4,0];
end;

# Reject a changed group, command or ordinal before recording followups
# for any other owner. Modes 1/2 are a sequential repeat and a revisit.
# Mode 3 checks the pending response study against its lifecycle token.
ACRepeatAuthorization := function(rows)
    local r;
    if Length(rows)<>1 then return [0,0,53]; fi;
    r:=rows[1];
    if not r[1] in [1..3] or Minimum(r{[2..4]})<=0 or r[2]<>r[3] or r[3]<>r[4] or
       Minimum(r{[5..10]})<0 or r[9]<>r[10]+1 or Minimum(r{[11..13]})<=0 or
       r[11]<>r[12] or r[12]<>r[13] or not ForAll(r{[14..17]},x->x in [0,1]) then
        return [0,0,54];
    fi;
    if r[1]=3 then
        if Sum(r{[5..8]})<>0 or Sum(r{[14..17]})<>0 then return [0,0,55]; fi;
        return [18,3];
    fi;
    if Minimum(r{[6..8]})=0 or r[6]<>r[7] or r[16]=0 then return [0,0,56]; fi;
    if r[1]=1 then
        if r[5]<>r[2] or r[7]<>r[8] or r[17]=0 then return [0,0,57]; fi;
    elif r[5]<>0 or r[7]=r[8] or r[14]=0 or r[15]=0 or r[17]=0 then
        return [0,0,58];
    fi;
    return [18,r[1]];
end;

# Reconstruction is audit-only. Unknown outcomes always block. An old
# reason survives only when it describes this exact receipt chain.
ACRepeatRecovery := function(rows)
    local r;
    if Length(rows)<>1 then return [0,0,59]; fi;
    r:=rows[1];
    if not r[2] in [0..2] or not ForAll(r{[1,3,4,5,6]},x->x in [0,1]) then return [0,0,60]; fi;
    if r[1]=1 then return [19,1]; fi;
    if r[2]>0 and Sum(r{[3..6]})=4 then return [19,2]; fi;
    return [19,0];
end;

# Staged preflight. Stop on the first failed obligation; a projection can
# require an endpoint preview, a local binding, or a proof read. Failure
# of a secondary use never vetoes the primary dispatch.
ACControlPreflight := function(rows)
    local r;
    if Length(rows)<>1 then return [0,0,61]; fi;
    r:=rows[1];
    if not r[1] in [1..5] or not ForAll(r{[2..8]},x->x in [0,1]) then return [0,0,62]; fi;
    if Sum(r{[[8,7,5,4,4][r[1]]+1..8]})<>0 then return [0,0,63]; fi;
    if r[1]=1 then
        if r[2]=0 then return [20,1]; fi;
        if r[3]=1 and Minimum(r{[4..8]})=0 then return [20,2]; fi;
    elif r[1]=2 then
        if r[2]=1 or r[3]=1 then return [20,3]; fi;
        if r[4]=0 and r[5]=0 then return [20,0]; fi;
        if r[6]=0 then return [20,4]; fi;
        if r[7]=1 then return [20,8]; fi;
        return [20,7];
    elif r[1]=3 or r[1]=5 then
        if r[1]=5 and r[4]=1 and (r[2]=0 or r[3]=1) then return [20,10]; fi;
        if r[2]=0 then return [20,5]; fi;
        if r[3]=1 then return [20,4]; fi;
        if r[1]=3 and r[4]=1 and r[5]=1 then return [20,9]; fi;
    elif r[1]=4 then
        if r[2]=0 then return [20,6]; fi;
        if r[3]=1 or r[4]=1 then return [20,3]; fi;
    fi;
    return [20,0];
end;

# Follow the original primary only. The first row describes the latest
# receipt. Each previous request must be from the same root, with strictly
# earlier sequence and the exact request identity recorded by its child.
ACGoalPermission := function(rows)
    local i,r,parent,revoked;
    if Length(Set(rows,r->r[2]))<>Length(rows) or Length(Set(rows,r->r[3]))<>Length(rows) then
        return [0,0,76];
    fi;
    revoked:=false;
    for i in [1..Length(rows)] do
        r:=rows[i];
        if Minimum(r{[1..4]})<=0 or Minimum(r{[5..8]})<0 or
           not r[9] in [0,1] or (r[5]=0 and r[6]<>0) then return [0,0,64]; fi;
        if r[9]=1 then
            if Length(rows)<>1 or Sum(r{[5..8]})<>0 then return [0,0,65]; fi;
            return [21,2];
        fi;
        if r[5]<>r[6] then revoked:=true; fi;
        if i=Length(rows) then
            if r[7]<>0 or r[8]<>0 then return [0,0,66]; fi;
        else
            parent:=rows[i+1];
            if r[1]<=parent[1] or r[7]<>parent[2] or r[8]<>parent[3] or
               parent[4]<>r[4] or r[2]=parent[2] or r[3]=parent[3] then return [0,0,67]; fi;
        fi;
    od;
    if revoked then return [21,1]; fi;
    return [21,0];
end;

# A different question paying the same command did not serve this goal.
ACGoalOffer := function(rows)
    local r,offered,selected,eligible;
    if Length(rows)<>1 then return [0,0,68]; fi;
    r:=rows[1];
    if not r[1] in [0..2] or not ForAll(r{[2,3,6,10]},x->x in [0,1]) or
       Minimum(r{[4,8,9]})<0 or Minimum(r{[5,7,11,12,13,14]})<=0 or
       r[11]<>r[12] or r[7]<>r[13] or r[14]=r[12] then return [0,0,69]; fi;
    offered:=r[4]>0;
    if (offered and (r[9]=0 or r[9]<>r[8] or r[1]<>1 or r[10]=1)) or
       (not offered and Sum(r{[2,3,9]})<>0) then return [0,0,70]; fi;
    eligible:=offered and r[2]=1 and r[3]=1;
    selected:=r[4]=r[5];
    if selected and (not eligible or r[6]=0 or r[7]<>r[8]) then return [0,0,71]; fi;
    if r[1]=2 or r[10]=1 then return [22,1]; fi;
    if not eligible then return [22,2]; fi;
    if selected then return [22,3]; fi;
    return [22,4];
end;

# Phase 1 opens an obligation only on the selected, supported and
# available successor. Phase 2 reads its subsequent payment. Status
# codes are 0 unknown, 1 supported, 2 refuted.
ACGoalOutcome := function(rows)
    local r;
    if Length(rows)<>1 then return [0,0,72]; fi;
    r:=rows[1];
    if not r[1] in [1,2] or not r[2] in [0,1] or not r[7] in [0,1] or
       not ForAll(r{[3..6]},x->x in [0..2]) then return [0,0,73]; fi;
    if r[1]=1 then
        if r[4]>1 or Sum(r{[5..7]})<>0 then return [0,0,74]; fi;
        if r[2]=0 then return [23,1,1]; fi;
        if r[3]=2 then return [23,1,2]; fi;
        if r[3]=0 or r[4]=0 then return [23,1,3]; fi;
        return [23,1,4];
    fi;
    if r[2]=1 then
        if r[4]=0 then return [23,2,1]; fi;
        if r[3]=1 and r[4]<>1 then return [0,0,75]; fi;
    fi;
    if r[7]=1 then return [23,2,2]; fi;
    if 2 in r{[3,5,6]} then return [23,2,3]; fi;
    if 0 in r{[3,5,6]} then return [23,2,1]; fi;
    if r[2]=1 then return [23,2,4]; fi;
    return [23,2,5];
end;

# The columns survive renaming and copying events: observed origin,
# missing origin, same event or group. A known overlap is conclusive.
ACSourceVerdict := function(rows)
    local r;
    if Length(rows)<>1 or not ForAll(rows[1],x->x in [0,1]) then return [0,0,77]; fi;
    r:=rows[1];
    if r[3]=1 then return [24,2]; fi;
    if r[2]=1 or r[1]=0 then return [24,0]; fi;
    return [24,1];
end;

# The outgoing observation cannot pay for the return. Each stage asks
# only for evidence required by the preceding stage.
ACMotionPayment := function(rows)
    local r,stage,width,out;
    if Length(rows)<>1 then return [0,0,78]; fi;
    r:=rows[1]; stage:=r[1];
    if not stage in [1..8] or not ForAll(r{[2..10]},x->x in [0,1]) then return [0,0,79]; fi;
    width:=[2,3,9,1,2,7,2,5][stage];
    if Sum(r{[width+2..10]})<>0 then return [0,0,80]; fi;
    out:=0;
    if stage=1 or stage=6 or stage=7 then
        if Minimum(r{[2..width+1]})=1 then out:=1; fi;
    elif stage=2 then
        if r[2]=1 then
            if r[4]=0 then return [0,0,81]; fi;
            out:=2;
        elif r[3]=0 then out:=3;
        elif r[4]=1 then out:=4;
        else out:=5; fi;
    elif stage=3 then
        if r[2]=0 then out:=6;
        elif Minimum(r{[3..6]})=0 then out:=7;
        elif Minimum(r{[7..10]})=0 then out:=8;
        else out:=9; fi;
    elif stage=4 then
        if r[2]=1 then out:=10; else out:=8; fi;
    elif stage=5 then
        if r[2]=1 and r[3]=1 then out:=1;
        elif r[2]=1 then out:=11; fi;
    elif stage=8 then
        if r[2]=1 then out:=12;
        elif Minimum(r{[3..6]})=1 then out:=13; fi;
    fi;
    return [25,stage,out];
end;

# Check a sparse policy on the reached states only. State rows carry
# the public menu and the successor scope. Every observed label binds
# one child on its entire belief. Only terminal nodes supply base cases.
ACFinitePolicy := function(rows)
    local query,n,i,j,h,r,k,reason,remaining,parents,todo,head,id,owner,headers;
    query:=rows[1][11];
    if not query in [0,1] then return [0,0,82]; fi;
    headers:=Filtered(rows,x->x[1]=1);
    n:=Length(headers);
    if n=0 or (query=1 and n<>1) then return [0,0,83]; fi;
    remaining:=List([1..n],x->0);
    parents:=List([1..n],x->[]);
    todo:=[];
    i:=1;
    for id in [1..n] do
        if i>Length(rows) then return [0,0,84]; fi;
        h:=rows[i]; i:=i+1;
        if h[1]<>1 or h[2]<>id or Minimum(h)<0 or h[4]>h[3] or h[5]>1 or
           h[6]>1 or h[7]>h[3] or h[9]>h[3] or h[11]<>query then return [0,0,85]; fi;
        if h[3]=0 then return [26,1]; fi;
        if h[4]<>h[3] then return [26,2]; fi;
        if h[5]=0 then return [26,3]; fi;
        if h[6]=1 then
            if h[8]<>0 then return [0,0,86]; fi;
            if query=0 and h[7]<>h[3] then return [26,9]; fi;
            Add(todo,id);
            continue;
        fi;
        reason:=0;
        for j in [1..h[3]] do
            if i>Length(rows) then return [0,0,87]; fi;
            r:=rows[i]; i:=i+1;
            if r{[1..3]}<>[2,id,j] or not ForAll(r{[4..9]},x->x in [0,1]) or
               r[10]<>0 or r[11]<>0 then return [0,0,88]; fi;
            if r[4]=0 then reason:=5;
            elif r[5]=0 or r[6]=0 or r[7]=1 or r[8]=0 then reason:=6; fi;
            if r[9]=1 then reason:=7; fi;
        od;
        if reason<>0 then return [26,reason]; fi;
        if h[8]=0 then return [0,0,89]; fi;
        for j in [1..h[8]] do
            if i>Length(rows) then return [0,0,90]; fi;
            r:=rows[i]; i:=i+1;
            if r{[1..3]}<>[3,id,j] or r[5]<1 or r[6]<0 or r[6]>r[5] or
               r{[7..11]}<>[0,0,0,0,0] then return [0,0,91]; fi;
            if r[5]<>r[6] then return [26,8]; fi;
            if query=0 then
                if not r[4] in [1..n] or headers[r[4]][3]<>r[5] then return [0,0,92]; fi;
                Add(parents[r[4]],id);
            elif r[4]<>0 then return [0,0,93]; fi;
        od;
        if query=0 and (h[9]<>h[3] or h[10]<>0) then return [26,9]; fi;
        remaining[id]:=h[8];
    od;
    if i<>Length(rows)+1 then return [0,0,94]; fi;
    if rows[1][6]=1 and n=1 then return [26,4]; fi;
    if query=1 then return [26,0]; fi;
    if ForAny([2..n],id->IsEmpty(parents[id])) then return [0,0,95]; fi;
    head:=1;
    while head<=Length(todo) do
        k:=todo[head]; head:=head+1;
        for owner in parents[k] do
            remaining[owner]:=remaining[owner]-1;
            if remaining[owner]=0 then Add(todo,owner); fi;
        od;
    od;
    if Length(todo)<>n then return [26,10]; fi;
    return [26,0];
end;

# Canonical question and command labels are local to this round.
# Propagate only from independent/early seeds, before priority begins.
ACExperimentEntry := function(rows)
    local h,n,m,version,seen,flags,seeds,admitted,hist,starts,branches,visual,
          spatial,priority,service,early,domains,commands,retries,conflict,r,q,i,out,x;
    h:=rows[1];
    n:=h[5]; m:=Length(rows)-1; version:=h[4];
    if h[1]<>0 or not h[2] in [0,1] or not h[3] in [0,1] or not version in [0..4] or
       n<1 or n>m or h{[6..13]}<>[0,0,0,0,0,0,0,0] then return [0,0,96]; fi;
    seen:=[]; seeds:=[]; hist:=[]; starts:=[]; branches:=[]; visual:=[]; spatial:=[];
    for i in [2..m+1] do
        r:=rows[i]; q:=r[1]; flags:=r{[2..6]};
        if not q in [1..n] or not ForAll(flags,x->x in [0,1]) or not r[7] in [0..2] or
           not r[9] in [0,1] or Minimum(r{[8..12]})<0 or not r[13] in [0..4] or
           (r[10]=0 and Sum(r{[7..13]})<>0) or (r[12]>0 and r[13]<>1) then return [0,0,97]; fi;
        if IsBound(seen[q]) then
            if seen[q]<>flags then return [0,0,98]; fi;
        else
            seen[q]:=flags;
            if r[2]=1 or r[3]=1 then Add(seeds,q); fi;
            if r[3]=1 then Add(starts,q); fi;
            if r[4]=1 then Add(hist,q); fi;
            if r[5]=1 then Add(branches,q); fi;
            if r[6]=1 then Add(visual,q); fi;
        fi;
    od;
    if Length(seen)<>n or not IsDenseList(seen) then return [0,0,99]; fi;
    early:=h[2]=1 and h[3]=0 and IsEmpty(hist) and IsEmpty(branches);
    if early then
        for r in rows do if r[7]>0 then Add(seeds,r[1]); fi; od;
    fi;
    seeds:=Set(seeds);
    domains:=Set(Filtered(rows,r->r[8]>0 and r[1] in seeds),r->r[8]);
    admitted:=Union(seeds,Set(Filtered(rows,r->r[8] in domains),r->r[1]));
    if IsEmpty(hist) then priority:=Set(starts); else priority:=Set(hist); fi;
    if version>=1 and IsEmpty(priority) and IsEmpty(branches) then
        spatial:=Set(Filtered(rows,r->r[9]=1),r->r[1]);
    fi;
    if IsEmpty(visual) then service:=spatial; else service:=Set(visual); fi;
    if IsEmpty(priority) and not IsEmpty(service) and IsSubset(Set(visual),Set(branches)) then
        commands:=Set(Filtered(rows,r->r[1] in service and r[10]>0),r->r[10]);
        retries:=Set(Filtered(rows,r->r[1] in service and r[11]>0),r->r[11]);
        conflict:=ForAny(rows,r->r[1] in admitted and not r[10] in commands and
            (r[13] in [2,3] or (r[13]=1 and not (version>=2 and r[12] in retries))));
        if conflict then spatial:=[]; else priority:=service; fi;
    fi;
    out:=[27,n];
    for q in [1..n] do
        x:=0;
        if q in seeds then x:=1; elif q in admitted then x:=2; fi;
        if q in priority then
            x:=x+4;
            if IsEmpty(hist) then x:=x+16; fi;
        fi;
        if q in spatial then x:=x+8; fi;
        Add(out,x);
    od;
    return out;
end;

# One writer per request. Every target has an independent inventory.
# Fixed writes and matching meter strips need no movable capacity.
ACProducerDomain := function(rows)
    local out,i,n,h,r,j,slot,counts,limits,first,required,kind;
    out:=[28,0]; i:=1; n:=0;
    while i<=Length(rows) do
        n:=n+1;
        h:=rows[i]; i:=i+1;
        if h[1]<>1 or h[2]<>n or not h[3] in [0..3] or not h[4] in [0..2] or
           h[4]<>rows[1][4] or h[5]<0 or h[5]+i-1>Length(rows) or h[6]<>0 or
           (h[5]>0 and (h[3]<>0 or h[4]<>0)) then return [0,0,100]; fi;
        # Typed goals bypass the pixel screen. Unknown writer families
        # cannot supply an exclusion theorem.
        kind:=0;
        if h[3]<>3 and h[4]<>1 then
            if h[3]>0 then kind:=h[3];
            elif h[4]=2 then kind:=3; fi;
        fi;
        first:=0; required:=0; counts:=[]; limits:=[];
        for j in [1..h[5]] do
            r:=rows[i]; i:=i+1;
            slot:=r[4];
            if r{[1..3]}<>[2,n,j] or slot<1 or slot>Length(counts)+1 or
               r[5]<0 or r[6]<>0 then return [0,0,101]; fi;
            if not IsBound(counts[slot]) then
                Add(counts,0); Add(limits,r[5]);
            elif limits[slot]<>r[5] then return [0,0,102]; fi;
            counts[slot]:=counts[slot]+1;
            if first=0 and counts[slot]>limits[slot] then
                first:=j; required:=counts[slot]; kind:=4;
            fi;
        od;
        Append(out,[kind,first,required]);
    od;
    out[2]:=n;
    return out;
end;

# Ordered AND/OR saturation of the backwards slice. Each producer is
# represented by a header [ordinal,0,output,arity] and its role occurrences
# [ordinal,position,role,isInput]. Only the first grounded owner of an output
# wakes its consumers. Another binding re-enters with a new restricted slice.
ACGroundPrograms := function(rows)
    local n,i,j,k,x,r,seen,wait,last,need,ready,outputs,ord,reply;
    n:=Length(rows);
    seen:=ListWithIdenticalEntries(n,0);
    last:=ListWithIdenticalEntries(n,0);
    wait:=List([1..n],x->[]);
    outputs:=[]; need:=[]; ready:=[]; i:=1;
    while i<=n do
        r:=rows[i]; ord:=Length(outputs)+1; x:=r[3]; k:=r[4];
        if r[1]<>ord or r[2]<>0 or not x in [1..n] or seen[x]=1 or
           k<0 or k>n-i then return [0,0,103]; fi;
        seen[x]:=2;
        Add(outputs,x); Add(need,0);
        for j in [1..k] do
            i:=i+1; r:=rows[i]; x:=r[3];
            if r[1]<>ord or r[2]<>j or not x in [1..n] or last[x]=ord or
               not r[4] in [0,1] or (seen[x]<>0 and seen[x]<>2-r[4]) then
                return [0,0,104];
            fi;
            last[x]:=ord; seen[x]:=2-r[4];
            if r[4]=0 then
                need[ord]:=need[ord]+1; Add(wait[x],ord);
            fi;
        od;
        if need[ord]=0 then Add(ready,ord); fi;
        i:=i+1;
    od;
    reply:=[29]; i:=1;
    while i<=Length(ready) do
        ord:=ready[i]; i:=i+1; x:=outputs[ord];
        if seen[x]=2 then
            seen[x]:=1; Add(reply,ord);
            for j in wait[x] do
                need[j]:=need[j]-1;
                if need[j]=0 then Add(ready,j); fi;
            od;
        fi;
    od;
    return reply;
end;

# A route may read retained slots only if they come from this receipt
# and the caller permits their use. Verification always uses every raw ref.
ACOriginRoute := function(rows)
    local r;
    r:=rows[1];
    if Length(rows)<>1 or r[1]<1 or r[2]<0 or r[2]>r[1] or
       not r[3] in [0,1] then return [0,0,105]; fi;
    if r[2]=0 then return [30,1,r[1]]; fi;
    if r[3]=1 then return [30,2,r[1]-r[2]]; fi;
    return [30,3,r[1]];
end;

# Source window, comparison, independent proof and adoption are separate
# commitments. Bit i names the i-th protected identity in row three. The
# trial can cite the earlier proposal, its record and its issue event, but
# it cannot read its own record or the future adoption event.
ACLineagePermission := function(rows)
    local clock,versions,names,publication;
    if Length(rows)<>4 then return [0,0,106]; fi;
    clock:=rows[1]; versions:=rows[2]; names:=rows[3]; publication:=rows[4];
    if Minimum(clock)<0 or Minimum(versions)<=0 or Minimum(names)<=0 or
       Minimum(publication{[1..3]})<=0 or Minimum(publication{[4,5]})<0 or
       Maximum(publication{[4,5]})>31 then return [0,0,107]; fi;
    if clock[2]=0 or clock[1]>clock[2] or clock[2]>=clock[3] or
       clock[3]>=clock[4] or clock[4]>=clock[5] or
       versions[1]<>versions[2] or versions[1]<>versions[3] or
       versions[4]<>versions[5] or versions[1]=versions[4] or
       Length(Set(names))<>5 or not ForAll(publication{[1..3]},x->x=names[1]) or
       publication[4]<>0 or QuoInt(publication[5],4) mod 2=1 or
       QuoInt(publication[5],16) mod 2=1 then return [31,0]; fi;
    return [31,1];
end;

ACTransaction := function(state,mode,rows)
    local t,r,k,i,bad,choice,rights,record;
    if IsEmpty(rows) or not mode in [1..Length(ACTransactionWidths)] or
       not ForAll(rows,x->Length(x)=ACTransactionWidths[mode]) then Error("bad transaction frame"); fi;
    # Read-only decisions can also be exercised in a pure kernel fixture.
    if mode=7 then return ACRemainingSuppliers(rows); fi;
    if mode=8 then return ACObservedGroups(rows); fi;
    if mode=10 then return ACGroundedConsumers(rows); fi;
    if mode=11 then return ACProofVerdict(rows); fi;
    if mode=12 then return ACRegistration(rows); fi;
    if mode=13 then return ACControlEvidence(rows); fi;
    if mode=14 then return ACScopedFacts(rows); fi;
    if mode=15 then return ACSeriesProof(rows); fi;
    if mode=16 then return ACStudyStep(rows); fi;
    if mode=17 then return ACRepeatQuestion(rows); fi;
    if mode=18 then return ACRepeatAuthorization(rows); fi;
    if mode=19 then return ACRepeatRecovery(rows); fi;
    if mode=20 then return ACControlPreflight(rows); fi;
    if mode=21 then return ACGoalPermission(rows); fi;
    if mode=22 then return ACGoalOffer(rows); fi;
    if mode=23 then return ACGoalOutcome(rows); fi;
    if mode=24 then return ACSourceVerdict(rows); fi;
    if mode=25 then return ACMotionPayment(rows); fi;
    if mode=26 then return ACFinitePolicy(rows); fi;
    if mode=27 then return ACExperimentEntry(rows); fi;
    if mode=28 then return ACProducerDomain(rows); fi;
    if mode=29 then return ACGroundPrograms(rows); fi;
    if mode=30 then return ACOriginRoute(rows); fi;
    if mode=31 then return ACLineagePermission(rows); fi;
    # Restart is only legal once in a fresh worker. The transport has
    # already validated all raw receipts against the public environment.
    if mode=1 then
        if IsBound(state.authority) then return [0,0,1]; fi;
        t:=rec(slot:=1,before:=0,reply:=0,sent:=0,ordinary:=0,phase:=1,events:=[]);
        for r in rows do
            if not ACConsumeCommand(t,r) then return [0,t.slot,2]; fi;
        od;
        if t.phase<>5 and t.before=0 then return [0,t.slot,3]; fi;
        state.authority:=t;
        return [t.phase,t.slot,t.sent,t.ordinary];
    fi;
    if not IsBound(state.authority) then return [0,0,4]; fi;
    t:=state.authority;
    if t.phase=5 then return [0,t.slot,5]; fi;
    if mode=9 then return ACScreenGrants(t,rows); fi;
    if mode=6 then
        # Reattach unsent tombstones, never an authorization to reissue.
        if t.phase<>1 or not IsEmpty(t.withdrawn) then return [0,t.slot,6]; fi;
        rights:=[]; record:=[];
        for r in rows do
            if r[1]<>t.slot or r[2]<>t.before or r[3]<=0 or r[3] in record or
               ACRightChange([r{[4..10]}])<>1 or r{[4..6]} in rights then return [0,t.slot,7]; fi;
            Add(record,r[3]); Add(rights,r{[4..6]});
        od;
        t.withdrawn:=record; t.lost:=rights;
        return [1,t.slot,Length(record)];
    fi;
    if mode=3 then
        if t.phase<>2 then return [0,t.slot,8]; fi;
        if ForAny(rows,x->x{[1..3]} in t.screened) then return [0,t.slot,28]; fi;
        bad:=ACRightChange(rows);
        if bad=fail or ForAny(rows,x->x{[1..3]} in t.lost) then return [0,t.slot,9]; fi;
        if bad>0 then
            Add(t.withdrawn,t.bound[4]); Add(t.lost,rows[bad]{[1..3]}); t.phase:=1;
            return [3,t.slot,bad];
        fi;
        t.phase:=3;
        return [2,t.slot,0];
    fi;
    if Length(rows)<>1 then return [0,t.slot,10]; fi;
    r:=rows[1];
    if r{[1..3]}<>[t.slot,t.before,t.reply] then return [0,t.slot,11]; fi;
    if mode=2 then
        # Freeze the selected command *and* the separately bound command.
        # Require matching public predecessor, menu and remaining budget.
        choice:=r{[9..11]};
        if t.phase<>1 or r[5]<>Length(t.withdrawn) or r[4] in t.withdrawn or
           r[6]<=0 or r[6]<>r[7] or not r[8] in [0..127] or
           choice<>r{[12..14]} or not ACCommandShape(choice) or
           (choice[1]=0 and (r[4]<>0 or r[5]<>0 or not IsEmpty(t.screened))) or
           (choice[1]>0 and (r[4]<=0 or QuoInt(r[8],2^(choice[1]-1)) mod 2=0))
        then return [0,t.slot,12]; fi;
        t.bound:=Concatenation(r{[1..4]},choice); t.phase:=2;
        return [1,t.slot,Length(t.withdrawn)];
    elif mode=4 then
        # Only the prepared action and sealed prediction can consume this
        # permission. After this point every failure requires a raw receipt.
        if t.phase<>3 or r{[1,2,3,4,6,7,8]}<>t.bound or
           (r[6]=0 and r[5]<>0) or (r[6]>0 and r[5]<=0) then return [0,t.slot,13]; fi;
        t.flight:=r; t.phase:=4;
        return Concatenation([4,t.slot],r{[6..8]});
    elif mode=5 then
        if t.phase<>4 or r{[1..8]}<>t.flight or not r[9] in [0,1] or
           not ACConsumeCommand(t,r) then return [0,t.slot,14]; fi;
        return [t.phase,t.slot,t.sent,t.ordinary];
    fi;
    Error("unknown action transaction");
end;
