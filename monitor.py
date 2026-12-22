#!/usr/bin/env python3
"""Read-only CCU catalog monitor. No RSI login, orders or purchase automation."""
import argparse
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from html.parser import HTMLParser
from pathlib import Path
from http.cookiejar import CookieJar
from urllib.request import Request, urlopen, build_opener, HTTPCookieProcessor

ROOT = Path(__file__).resolve().parent
RSI = 'https://robertsspaceindustries.com/pledge/?openshipupgrade=1'
FRESH_HEADERS = {'User-Agent':'Galaxy-CCU-watch/1.2 (read-only; hourly)', 'Accept-Language':'en-US,en;q=0.9', 'Cache-Control':'no-cache, no-store, max-age=0', 'Pragma':'no-cache'}
URLS = {'ladder': 'https://cculadder.com/', 'ships': 'https://cculadder.com/ships/',
        'citadel': 'https://www.citadelsc.com/en/trade/promos',
        'notifier': 'https://starnotifier.com/daily-warbonds'}


def key(s):
    return re.sub(r'[^a-z0-9]+', '', unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower())


def dollars(s):
    return [int(x.replace(',', '')) for x in re.findall(r'\$\s*(\d[\d,]*)(?![\d.,])', s)]


class Extract(HTMLParser):
    """Gather headings, table rows, list entries and visible text without JS."""
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.parts, self.stack, self.records = [], [], []
        self.ignore = 0
        self.feed(html)
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'template'):
            self.ignore += 1
        if not self.ignore and tag in ('h1', 'h2', 'h3', 'h4', 'tr', 'li', 'a', 'td', 'th'):
            self.stack.append([tag, [], len(self.parts)])
    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'template'):
            self.ignore = max(0, self.ignore - 1)
            return
        if self.ignore:
            return
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                t, p, idx = self.stack.pop(i)
                self.records.append((t, ' '.join(p), idx))
                break
    def handle_data(self, data):
        if self.ignore:
            return
        s = ' '.join(data.split())
        if s:
            self.parts.append(s)
            for item in self.stack:
                item[1].append(s)
    def headings(self):
        return sorted((idx, tag, s) for tag,s,idx in self.records if tag in ('h1','h2','h3','h4'))


def get(url):
    # Unique URL and revalidation headers: no cached HTTP response requested.
    url += ('&' if '?' in url else '?') + '_ccu_check=' + str(time.time_ns())
    request = Request(url, headers=FRESH_HEADERS)
    with urlopen(request, timeout=25) as r:
        print(f'HTTP {r.status} {url.split("?")[0]} Date={r.headers.get("Date")} Age={r.headers.get("Age", "unknown")} X-Cache={r.headers.get("X-Cache", "unknown")}')
        return r.read(8_000_000).decode('utf-8', 'replace')


def rsi_catalog(cfg):
    """Anonymous read-only GraphQL queries to the official ship-upgrade service.
    The API is unofficially documented and may change; fail closed to public catalogs.
    Never sends account credentials, cart mutations or purchases.
    """
    base = 'https://robertsspaceindustries.com'
    endpoint = base + '/pledge-store/api/upgrade'
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    headers = dict(FRESH_HEADERS, **{'Content-Type':'application/json', 'Accept':'application/json', 'Origin':base, 'Referer':base+'/pledge/'})
    def query(q, variables=None):
        body=json.dumps({'query':q,'variables':variables or {}}).encode()
        req=Request(endpoint, data=body, headers=headers)
        with opener.open(req, timeout=25) as r:
            print(f'RSI GraphQL HTTP {r.status} Date={r.headers.get("Date")} Age={r.headers.get("Age", "unknown")}')
            doc=json.load(r)
        if doc.get('errors') or not isinstance(doc.get('data'),dict):
            raise ValueError('RSI API no devuelve datos GraphQL válidos')
        return doc['data']
    init='query initShipUpgrade { ships { id name msrp } app { pricing { currencyCode isTaxInclusive taxRate } } }'
    try:
        data=query(init)
    except Exception:
        # Public anonymous session initialization, not an account login.
        req=Request(base+'/api/account/v2/setAuthToken', data=b'', headers=headers)
        with opener.open(req, timeout=15) as r: r.read(100000)
        data=query(init)
    pricing=data['app']['pricing']
    if pricing['currencyCode']!='USD' or (pricing['isTaxInclusive'] and float(pricing['taxRate'] or 0)!=0):
        raise ValueError('RSI no devuelve USD sin IVA; no se mezclan monedas')
    ships={}; byid={}
    for ship in data['ships']:
        if not ship.get('msrp') or not ship.get('name'): continue
        value=float(ship['msrp'])/100
        if not value.is_integer(): continue
        k=key(ship['name']); item={'name':ship['name'],'value':int(value),'on_sale':False,'id':int(ship['id'])}
        ships[k]=item; byid[item['id']]=k
    if len(ships)<30 or not 50<=ships.get(key(cfg['start']['name']),{}).get('value',0)<=150:
        raise ValueError('RSI catálogo incompleto, nombre inicial o unidad monetaria sin validar')
    q='query filterShips($fromId: Int) { to(from: $fromId) { ships { id skus { title available upgradePrice } } } }'
    memo={}; rows=set(); verified=set()
    def from_ship(k):
        if k not in memo:
            item=ships[k]; result=query(q,{'fromId':item['id']})['to']['ships']
            if not isinstance(result,list): raise ValueError('RSI lista de upgrades inválida')
            entries=[]
            for target in result:
                dk=byid.get(int(target['id']))
                if dk is None: continue
                dest=ships[dk]
                for sku in target.get('skus') or []:
                    if not sku.get('available') or sku.get('upgradePrice') is None: continue
                    price=float(sku['upgradePrice'])/100
                    if not price.is_integer() or not 0<price<=dest['value']-item['value']: continue
                    dest['on_sale']=True
                    if 'warbond' not in sku.get('title','').lower(): continue
                    wb=item['value']+int(price)
                    if wb>=dest['value']: continue
                    entries.append((dk,wb,int(price)))
            memo[k]=entries
        return memo[k]
    gaps=segments(cfg,ships)
    for (a,av),(b,bv) in gaps:
        if av==bv: continue
        if key(a) not in ships or key(b) not in ships: raise ValueError('RSI no reconoce un extremo de la cadena')
        for dk,wb,price in from_ship(key(a)):
            dest=ships[dk]; dv=dest['value']
            if not (av<dv<=bv and (dv<bv or dk==key(b))): continue
            rows.add((dest['name'],dv,wb)); sig=f'{dk}:{dv}:{wb}'
            if 5<=price<=10: verified.add((sig,key(a),price))
            origins=[k for k,v in ships.items() if av<v['value']<dv and 5<=wb-v['value']<=10]
            # Try several nearby origins; only exact available RSI CCUs are verified.
            for k in sorted(origins,key=lambda k: (not ships[k]['on_sale'],-ships[k]['value'],k))[:4]:
                if (dk,wb,wb-ships[k]['value']) in from_ship(k):
                    verified.add((sig,k,wb-ships[k]['value']))
                    break
    print(f'RSI oficial: {len(ships)} naves, {len(rows)} ofertas relevantes, {len(verified)} CCU baratos verificados, {len(memo)} consultas de origen')
    return ships, list(rows), verified


def parse_ships(html):
    p = Extract(html)
    result = {}
    for tag,s,_ in p.records:
        if tag != 'li': continue
        m = re.match(r'^(.+?)\s*\$\s*(\d[\d,]*)(?:\s|$)', s)
        if not m: continue
        name = m[1].strip()
        value = int(m[2].replace(',', ''))
        if name and value > 0:
            result[key(name)] = {'name': name, 'value': value, 'on_sale': 'On sale' in s}
    if len(result) < 30:
        raise ValueError('Catálogo de naves incompleto o formato cambiado')
    return result


def parse_wb(html, source):
    p = Extract(html)
    data = []
    if source == 'ladder':
        for tag,s,idx in p.records:
            if tag != 'tr': continue
            ds = dollars(s)
            if len(ds) != 3 or ds[0]-ds[1] != ds[2] or ds[2] <= 0: continue
            # First cell is the ship; table includes only actual CCUs.
            cells = sorted((i,x) for t,x,i in p.records if t=='td' and idx <= i < idx+len(s.split())+8)
            name = next((x for i,x in cells if i==idx), None)
            if not name:
                name = s.split('$',1)[0].strip()
            if name: data.append((name, ds[0], ds[1]))
    else:
        heads = p.headings()
        active = False
        for i,(idx,tag,s) in enumerate(heads):
            if tag=='h2':
                active = ('Upgrades (CCU)' in s if source=='citadel' else 'CCU Warbonds' in s and 'Extra' not in s)
            if not active or tag!='h3': continue
            end = heads[i+1][0] if i+1<len(heads) else len(p.parts)
            contents=' '.join(p.parts[idx:end])
            if source=='citadel':
                if not s.startswith('Upgrade to '): continue
                ds=dollars(contents)
                if len(ds)>=2 and ds[1]>ds[0]: data.append((s.removeprefix('Upgrade to '),ds[1],ds[0]))
            else:
                wb=re.search(r'Warbond Edition\s*(\d[\d,]*)\s*\$', contents)
                std=re.search(r'Standard Edition\s*(\d[\d,]*)\s*\$', contents)
                if wb and std:
                    v,w=int(std[1].replace(',','')),int(wb[1].replace(',',''))
                    if v>w: data.append((s,v,w))
    if not data:
        raise ValueError(f'{source}: lista CCU vacía o formato cambiado; no se interpreta como retirada de ofertas')
    return data


def normalize_offers(data, sources):
    offers = {}
    for source, rows in sources.items():
        for name,value,wb in rows:
            k=key(name)
            # Ladder table normally supplies the ship in its first cell; repair known maker suffixes if needed.
            if k not in data:
                matches=[x for x in data if k.startswith(x) and data[x]['value']==value]
                if len(matches)==1:k=matches[0]
            item=data.get(k, {'name':name,'value':value,'on_sale':True})
            sig=f'{k}:{value}:{wb}'
            if not 0 < wb < value: continue
            offers.setdefault(sig,{'key':k,'name':item['name'],'value':value,'wb':wb,'sources':[]})['sources'].append(source)
    return offers


def segments(cfg, ships):
    def curr(name, fallback): return ships.get(key(name), {}).get('value',fallback)
    start=cfg['start']; end=cfg['target']; a=(start['name'],curr(start['name'],start['value']))
    out=[]
    for h in cfg['held']:
        b=(h['from'],curr(h['from'],h['from_value']))
        out.append((a,b)); a=(h['to'],curr(h['to'],h['to_value']))
    out.append((a,(end['name'],curr(end['name'],end['value']))))
    if any(a[1]>b[1] for a,b in out): raise ValueError('Los valores actuales hacen incompatible la cadena guardada; revisión manual')
    return out


def plan(cfg, ships, offers):
    route=[]; cost=0; candidates=[]
    live={k:dict(v) for k,v in ships.items() if v['on_sale']}
    for o in offers.values():
        live.setdefault(o['key'], {'name':o['name'],'value':o['value'],'on_sale':True})
    by_key={}
    for sig,o in offers.items():
        by_key.setdefault(o['key'],[]).append((sig,o))
    for (a,av),(b,bv) in segments(cfg,ships):
        ak,bk=key(a),key(b)
        if av==bv:
            if ak==bk:
                route.extend({'from':h['from'],'to':h['to'],'usd':0,'held':True} for h in cfg['held'] if key(h['from'])==bk)
                continue
            return None,[],[]
        nodes={k:v for k,v in live.items() if av<v['value']<bv}
        nodes[ak]={'name':a,'value':av}; nodes[bk]={'name':b,'value':bv}
        best={ak:(0,[])}
        for dest,d in sorted(nodes.items(),key=lambda z:z[1]['value']):
            if dest==ak: continue
            for src,(previous,path) in list(best.items()):
                sv=nodes[src]['value']; dv=d['value']
                if sv>=dv: continue
                variants=[]
                if dest in live: variants.append((dv-sv,None))
                for sig,o in by_key.get(dest,[]):
                    if o['value']==dv and o['wb']-sv>=5:
                        variants.append((o['wb']-sv,sig))
                        if dv-o['wb']>=cfg['min_saving_usd']:
                            candidates.append((sig,nodes[src]['name'],d['name'],o['wb']-sv,dv-o['wb']))
                for price,sig in variants:
                    edge={'from':nodes[src]['name'],'to':d['name'],'usd':price,'offer':sig}
                    proposal=(previous+price,path+[edge])
                    if dest not in best or (proposal[0],len(proposal[1]))<(best[dest][0],len(best[dest][1])): best[dest]=proposal
        if bk not in best: return None,[],candidates
        c,edges=best[bk]; cost+=c; route+=edges
        for h in cfg['held']:
            if key(h['from'])==bk: route.append({'from':h['from'],'to':h['to'],'usd':0,'held':True})
    return cost,route,candidates


def eur(amount): return str(Decimal(str(amount)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))


def publish(title, msg):
    topic=os.environ.get('NTFY_TOPIC','')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',topic): raise ValueError('Configura el secret NTFY_TOPIC en GitHub')
    server=os.environ.get('NTFY_SERVER','https://ntfy.sh').rstrip('/')
    if not server.startswith('https://'): raise ValueError('NTFY_SERVER debe usar HTTPS')
    payload=json.dumps({'topic':topic,'title':title,'message':msg,'priority':4,'tags':['rocket'],'click':RSI},ensure_ascii=False).encode()
    headers={'Content-Type':'application/json'}
    if os.environ.get('NTFY_TOKEN'): headers['Authorization']='Bearer '+os.environ['NTFY_TOKEN']
    with urlopen(Request(server+'/',data=payload,headers=headers),timeout=20) as r: r.read()


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--dry-run',action='store_true'); ap.add_argument('--test-notification',action='store_true'); args=ap.parse_args()
    if args.test_notification:
        publish('CCU: prueba','El aviso de ntfy funciona. No se ha comprado nada.'); return
    cfg=json.loads((ROOT/'config.json').read_text()); statefile=ROOT/'state.json'
    old=json.loads(statefile.read_text()) if statefile.exists() else {'seen':[],'last_cost':None,'values':{}}
    sources={}; verified=set(); official=False
    try:
        ships, rows, verified=rsi_catalog(cfg)
        sources['RSI oficial']=rows; official=True
    except Exception as e:
        print(f'RSI directo no disponible: {e}; usando catálogos de respaldo',file=sys.stderr)
        ships=parse_ships(get(URLS['ships']))
        for s in ('citadel','ladder','notifier'):
            try: sources[s]=parse_wb(get(URLS[s]),s)
            except Exception as e: print(f'Fuente {s} no disponible: {e}',file=sys.stderr)
        if not sources: raise RuntimeError('No hay fuentes CCU legibles; estado conservado')
    offers=normalize_offers(ships,sources)
    # Exclude offers targeting protected, already-owned edges or outside open segments.
    gaps=segments(cfg,ships)
    offers={sig:o for sig,o in offers.items() if any(av<o['value']<=bv and o['wb']>=av+5 and (o['value']<bv or o['key']==key(b)) for (a,av),(b,bv) in gaps)}
    cost,route,candidates=plan(cfg,ships,offers)
    # A cheap CCU can be secured even if its origin is not currently sold.
    # Keep the complete route calculation separate and verify eligibility in RSI.
    candidates=[]
    for (a,av),(b,bv) in gaps:
        origins={key(a): {'name':a,'value':av}}
        origins.update({k:v for k,v in ships.items() if av<v['value']<bv})
        for sig,o in offers.items():
            if not (av<o['value']<=bv and (o['value']<bv or o['key']==key(b))): continue
            saving=o['value']-o['wb']
            if saving<cfg['min_saving_usd']: continue
            for v in origins.values():
                price=o['wb']-v['value']
                if 5<=price<=10 and (not official or (sig,key(v['name']),price) in verified) and cfg['spent_eur']+price*cfg['eur_per_usd_with_vat']<=cfg['budget_eur']:
                    candidates.append((sig,v['name'],o['name'],price,saving))
    seen=set(old.get('seen',[])); fresh=[]
    for sig in sorted({c[0] for c in candidates}-seen):
        options=[c for c in candidates if c[0]==sig]
        fresh.append(min(options,key=lambda c:c[3]))
    values={key(n):v for pair in gaps for n,v in pair}
    price_changes=[f'{n}: ${old["values"][k]} → ${v}' for pair in gaps for n,v in pair for k in [key(n)] if k in old.get('values',{}) and old['values'][k]!=v]
    factor=cfg['eur_per_usd_with_vat']; total=None if cost is None else cfg['spent_eur']+cost*factor
    same_target=old.get('target')==key(cfg['target']['name'])
    improvement=same_target and cost is not None and old.get('last_cost') is not None and cost<old['last_cost']
    threshold='objetivo' if total is not None and total<=cfg['budget_eur'] else 'alternativa' if total is not None and total<=cfg['exception_eur'] else None
    threshold_new=threshold and (not same_target or threshold!=old.get('threshold'))
    msg=[]
    for sig,src,dst,c,saving in fresh:
        o=offers[sig]
        msg.append(f'{src} → {dst}: ${c} (~{eur(c*factor)} € IVA incl.); ahorro ${saving}. Fuentes: {", ".join(o["sources"])}. {"Origen confirmado en RSI" if official else "Origen a comprobar en RSI"}.')
    msg.extend(dict.fromkeys(price_changes))
    availability={key(b):bool(ships.get(key(b),{}).get('on_sale')) for (a,av),(b,bv) in gaps if av<bv}
    if official:
        for (a,av),(b,bv) in gaps:
            k=key(b)
            if availability.get(k) and old.get('availability',{}).get(k) is False:
                msg.append(f'{b} vuelve a estar disponible como destino CCU en RSI; revisar ruta y presupuesto.')
    relevant=bool(msg or improvement or threshold_new)
    if relevant:
        if cost is not None:
            msg.append('Ruta estimada: '+'; '.join(f'{e["from"]} → {e["to"]} '+('YA COMPRADO' if e.get('held') else f'${e["usd"]}') for e in route))
            msg.append(f'Pendiente ${cost} (~{eur(cost*factor)} €). Total con lo comprado ({eur(cfg["spent_eur"])} €): {eur(total)} €; objetivo {cfg["budget_eur"]} €.')
            if threshold=='alternativa': msg.append('Alternativa excepcional: ruta completa ahora por hasta 160 €. Podría evitar esperar otras promociones, pero no se pueden garantizar 1–2 meses de ahorro.')
            if total>cfg['exception_eur']: msg.append('Aún fuera de presupuesto: no completar ahora.')
        else: msg.append('No se pudo reconstruir una ruta completa con el catálogo actual.')
        msg.append(f'Pagado: {eur(cfg["spent_eur"])} €; queda hasta objetivo: {eur(cfg["budget_eur"]-cfg["spent_eur"])} €. Margen excepcional: {cfg["exception_eur"]} € total.')
        msg.append('Estimación de catálogos públicos; verifica precio final, elegibilidad y caducidad en RSI. No aplicar todavía.')
        body='\n'.join(msg)
        print(body)
        if not args.dry_run: publish(f'{cfg["target"]["name"]}: nueva oportunidad CCU',body)
    else: print(f'Sin novedades útiles. Pendiente estimado: {cost} USD; fuentes: {", ".join(sources)}')
    if not args.dry_run:
        state={'seen':sorted(seen|{c[0] for c in candidates}), 'last_cost':cost,'values':values,'threshold':threshold,'target':key(cfg['target']['name']),'availability':availability if official else old.get('availability',{})}
        statefile.write_text(json.dumps(state,indent=2,ensure_ascii=False)+'\n')

if __name__=='__main__': main()
