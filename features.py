"""Read one visible prefix only. Every score in steps is from the root player's perspective."""
from math import tanh, sqrt
from statistics import median

if not __debug__:
    raise RuntimeError("Assertions required")
if not isinstance(steps,list) or len(steps)>60:
    raise ValueError("Expected at most sixty visible plies")
m=board.parse_uci(move)
if not m or m.uci()!=move:
    raise ValueError("Expected a legal canonical move")
side=board.turn
pos=board.copy(stack=not steps)
pos.push(m)
n=len(steps)
if n:
    if any(s["outcome"] is not None for s in steps[:-1]):
        raise ValueError("Moves beyond game end")
    terminal=steps[-1]["outcome"]
else:
    out=pos.outcome(claim_draw=True)
    terminal=out.result() if out else None
if terminal is None and n not in (20,40,60):
    raise ValueError("Unfinished trajectories require 20, 40 or 60 plies")
perspective=["1-0","1/2-1/2","0-1"][::1 if side else -1]
if terminal is not None and terminal not in perspective:
    raise ValueError("Invalid terminal outcome")
weight=(0,1,3.2,3.3,5,9)
diff=sum(weight[j]*(pos.pieces_mask(j,side).bit_count()-pos.pieces_mask(j,not side).bit_count()) for j in range(1,6))
pieces=pos.occupied.bit_count()
end=board.occupied.bit_count()<=10
base_features=dict(material=tanh(diff/5),abs_material=tanh(abs(diff)/5),pieces=pieces/32,
                   pawns=pos.pawns.bit_count()/16,check=int(pos.is_check()),endgame=int(end))
stay=1.
exposed=[0.,0.]
cp=[]
for i,s in enumerate(steps):
    if s["rank"]!=1 or s["eligible"] not in (1,2,3) or type(s["cp"]) is not int:
        raise ValueError("Invalid principal line")
    hazard=1.-.97/sum((.97,.02,.01)[:s["eligible"]])
    exposed[i%2]+=stay*hazard
    stay*=1.-hazard
    cp.append(s["cp"])
exact=terminal is not None and stay==1.
rule=[float(r==terminal) for r in perspective] if exact else None
features=base_features.copy()
if n:
    recent=median(cp[-4:])
    trend=tanh(recent/300)
    group=[tanh(v/300) for v in cp]
    avg=sum(group)/n
    volatility=sqrt(sum((v-avg)**2 for v in group)/n)
    last=steps[-12:]
    features.update(plies=n/60,score=trend,abs_score=abs(trend),fine=tanh(recent/70),abs_fine=tanh(abs(recent)/70),
        broad=tanh(recent/900),abs_broad=tanh(abs(recent)/900),first=group[0],abs_first=abs(group[0]),
        mean=avg,mean_abs=sum(abs(v) for v in group)/n,volatility=volatility,
        change=trend-avg,span=max(group)-min(group),floor=min(group),ceiling=max(group),
        zero=float(abs(recent)<1),recent_draw=sum(abs(v)<=5 for v in cp[-8:])/len(cp[-8:]),
        repeats=sum(s["repeat"] for s in last)/len(last),check_count=sum(s["check"] for s in last)/len(last),
        captures=sum(s["capture"] for s in last)/len(last),opp_first=exposed[0],own_first=exposed[1],
        end_score=int(end)*trend,end_abs_score=int(end)*abs(trend),end_draw=int(end)*int(abs(recent)<1),
        end_volatility=int(end)*volatility,stay_score=stay*trend,stay_abs=stay*abs(trend))
    for idx,key in enumerate(("win","draw","loss")):
        flag=int(terminal==perspective[idx])
        features["line_"+key]=flag
        features["stay_"+key]=flag*stay
