import json
import unittest
from pathlib import Path
from monitor import parse_wb, parse_ships, normalize_offers, plan, key

CFG=json.loads(Path(__file__).with_name('config.json').read_text())

def ship(name,value,on=True):return {'name':name,'value':value,'on_sale':on}

class MonitorTests(unittest.TestCase):
    def setUp(self):
        rows=[('Avenger Titan Renegade',75),('Gladius',90),('Hull A',100),('M60',110),('C1 Spirit',125),('Marauder',150),('Prospector',175),('RAFT',190),('Hyūn',220),('Corsair',250),('Constellation Mk V Centaurus',300)]
        self.ships={key(n):ship(n,v) for n,v in rows}
    def test_baseline(self):
        cost,route,candidates=plan(CFG,self.ships,{})
        self.assertEqual(cost,170)
        self.assertEqual(sum(bool(e.get('held')) for e in route),2)
    def test_warbond(self):
        offers=normalize_offers(self.ships,{'citadel':[('M60',110,95),('Prospector',175,155),('Corsair',250,230),('Constellation Mk V Centaurus',300,275)]})
        cost,route,candidates=plan(CFG,self.ships,offers)
        self.assertEqual(cost,90)
        self.assertTrue(any(c[1]=='Gladius' and c[3]==5 for c in candidates))
        self.assertEqual(sum(bool(e.get('held')) for e in route),2)
    def test_standalone_excluded(self):
        h='<h2>Ships 2</h2><h3>M60</h3>$95 <del>$110</del><h2>Upgrades (CCU) 1</h2><h3>Upgrade to Marauder</h3>$135 <del>$150</del> You save $15<h2>Packs 1</h2><h3>Extra</h3>$5 $10'
        self.assertEqual(parse_wb(h,'citadel'),[('Marauder',150,135)])
    def test_notifier_sections(self):
        h='<h2>Today\'s CCU Warbonds</h2><h3>Hyūn</h3><div>Warbond Edition 200$</div><div>Standard Edition 220$</div><h2>Today\'s Extra (standalone ships) Warbonds</h2><h3>M60</h3>Warbond Edition 95$ Standard Edition 110$'
        self.assertEqual(parse_wb(h,'notifier'),[('Hyūn',220,200)])
    def test_ladder(self):
        h='<table><tr><td><a>Hyūn</a></td><td>Gatac</td><td>$220</td><td>$200</td><td>$20</td></tr></table>'
        self.assertEqual(parse_wb(h,'ladder'),[('Hyūn',220,200)])
    def test_ships(self):
        h='<ul>'+''.join(f'<li><a>Ship {i}</a> <span>${i+75}</span> <b>On sale</b></li>' for i in range(40))+'</ul>'
        self.assertEqual(parse_ships(h)['ship0']['value'],75)
        self.assertTrue(parse_ships(h)['ship0']['on_sale'])
    def test_held_never_skipped(self):
        offers=normalize_offers(self.ships,{'citadel':[('Marauder',150,80),('Hyūn',220,90)]})
        cost,route,_=plan(CFG,self.ships,offers)
        self.assertEqual(cost,170)
        self.assertEqual(sum(bool(e.get('held')) for e in route),2)
    def test_malformed(self):
        with self.assertRaises(ValueError):parse_wb('<h2>Just an error</h2>','citadel')

if __name__=='__main__':unittest.main()
