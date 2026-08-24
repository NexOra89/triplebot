import json, math, urllib.request
from pathlib import Path
from datetime import datetime, timezone

STATE = Path("docs/data/state.json")
SYMBOLS = ["BTCUSDT","ETHUSDT","SOLUSDT"]
FEE = 0.001
SLIPPAGE = 0.0005

CONFIG = {
 "prudente":{"name":"Prudente","allocation":0.14,"stop":0.012,"take":0.020,"threshold":3},
 "aggressivo":{"name":"Aggressivo","allocation":0.30,"stop":0.018,"take":0.032,"threshold":2},
 "adattivo":{"name":"Adattivo","allocation":0.22,"stop":0.015,"take":0.026,"threshold":3},
}

def get_json(url):
    req=urllib.request.Request(url,headers={"User-Agent":"TripleBot-Paper/0.2"})
    with urllib.request.urlopen(req,timeout=20) as r: return json.load(r)

def klines(sym):
    raw=get_json(f"https://api.binance.com/api/v3/klines?symbol={sym}&interval=15m&limit=120")
    return [{"c":float(x[4]),"v":float(x[5])} for x in raw]

def ema(a,n):
    if len(a)<n:return None
    e=sum(a[:n])/n;k=2/(n+1)
    for x in a[n:]:e=x*k+e*(1-k)
    return e

def rsi(a,n=14):
    d=[b-a for a,b in zip(a[-n-1:-1],a[-n:])]
    g=sum(max(x,0) for x in d)/n;l=sum(max(-x,0) for x in d)/n
    return 100 if l==0 else 100-100/(1+g/l)

def signal(bot,c):
    a=[x["c"] for x in c];v=[x["v"] for x in c];p=a[-1];r=rsi(a)
    e9,e20,e21,e50=ema(a,9),ema(a,20),ema(a,21),ema(a,50)
    vb=v[-1]>(sum(v[-20:])/20)*1.10;s=0;why=[]
    def add(cond,n,label):
        nonlocal s
        if cond:s+=n;why.append(label)
    if bot=="prudente":
        add(e20>e50,2,"trend");add(48<=r<=67,1,"RSI");add(p>e20,1,"EMA20");add(vb,1,"volume")
    elif bot=="aggressivo":
        add(e9>e21,2,"momentum");add(r>52,1,"RSI");add(a[-1]>a[-4],1,"spinta");add(vb,1,"volume")
    else:
        add(e20>e50,1,"trend");add(e9>e21 and r>50,1,"momentum")
        add(a[-1]>max(a[-8:-1]),1,"breakout");add(42<=r<=70,1,"regime RSI");add(vb,1,"volume")
    return s,", ".join(why) or "nessun segnale"

def initial():
    return {"version":"0.2","paper":True,"started_at":None,"updated_at":None,"prices":{},
      "bots":{k:{"name":v["name"],"cash":1000.0,"position":None,"trades":[],"equity_history":[]} for k,v in CONFIG.items()}}

def load():
    if STATE.exists():
        try:return json.loads(STATE.read_text())
        except:pass
    return initial()

def save(s):
    STATE.parent.mkdir(parents=True,exist_ok=True)
    STATE.write_text(json.dumps(s,ensure_ascii=False,indent=2))

def main():
    s=load(); now=datetime.now(timezone.utc).isoformat()
    if not s.get("started_at"):s["started_at"]=now
    market={x:klines(x) for x in SYMBOLS}; prices={x:market[x][-1]["c"] for x in SYMBOLS};s["prices"]=prices
    for bid,cfg in CONFIG.items():
        b=s["bots"][bid];pos=b.get("position")
        if pos:
            px=prices[pos["symbol"]]
            if px<=pos["stop"] or px>=pos["take"]:
                reason="STOP LOSS" if px<=pos["stop"] else "TAKE PROFIT"
                exitp=px*(1-SLIPPAGE);gross=pos["qty"]*exitp;fee=gross*FEE;back=gross-fee;pnl=back-pos["cost"]
                b["cash"]+=back;b["position"]=None
                b["trades"].append({"time":now,"side":"SELL","symbol":pos["symbol"],"price":exitp,"fee":fee,"pnl":pnl,"reason":reason})
        else:
            cand=[]
            for sym in SYMBOLS:
                score,why=signal(bid,market[sym]);cand.append((score,sym,why))
            score,sym,why=max(cand)
            if score>=cfg["threshold"]:
                alloc=b["cash"]*cfg["allocation"];buy=prices[sym]*(1+SLIPPAGE);fee=alloc*FEE;qty=(alloc-fee)/buy;cost=qty*buy+fee
                b["cash"]-=cost;b["position"]={"symbol":sym,"qty":qty,"entry":buy,"cost":cost,"stop":buy*(1-cfg["stop"]),"take":buy*(1+cfg["take"]),"opened":now}
                b["trades"].append({"time":now,"side":"BUY","symbol":sym,"price":buy,"fee":fee,"pnl":None,"reason":f"score {score}: {why}"})
        eq=b["cash"]+(b["position"]["qty"]*prices[b["position"]["symbol"]] if b["position"] else 0)
        b["equity_history"].append({"time":now,"equity":round(eq,4)})
        b["equity_history"]=b["equity_history"][-3000:];b["trades"]=b["trades"][-1000:]
    s["updated_at"]=now;save(s)

if __name__=="__main__":main()
