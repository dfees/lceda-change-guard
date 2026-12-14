import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from eda_pair.impact import explain
a,b,c,d=[('R'+str(i),'1') for i in range(1,5)]
class TestImpact(unittest.TestCase):
    def test_move(self):
        r=explain({'x':[a,b],'y':[c,d]},{'x':[a],'y':[b,c,d]})
        self.assertEqual((r['lostCommonPairs'],r['gainedCommonPairs']),(1,2))
        self.assertEqual(len(r['affected']),4)
        self.assertEqual(r['splits'],[('x',['x','y'])])
        self.assertEqual(r['merges'],[('y',['x','y'])])
    def test_label_only(self):
        r=explain({'x':[a,b]},{'z':[b,a]})
        self.assertEqual(r['renames'],[('x','z')])
        self.assertTrue(all(not p['lostPeers'] and not p['gainedPeers'] for p in r['affected']))
    def test_order(self):
        self.assertFalse(explain({'x':[a,b]},{'x':[b,a]})['affected'])
    def test_lost(self):
        r=explain({'x':[a,b]},{'x':[a]})
        self.assertEqual((r['lostCommonPairs'],r['noLongerInExport']),(0,1))
        self.assertFalse(r['splits'])
    def test_no_match(self):self.assertRaises(ValueError,explain,{'x':[a]},{'x':[c]})
    def test_ambiguous(self):self.assertRaises(ValueError,explain,{'x':[a],'z':[a]},{'x':[a]})
    def test_empty(self):self.assertRaises(ValueError,explain,{},{})
    def test_overlapping(self):
        r=explain({'x':[a,b],'y':[c,d]},{'x':[a,d],'y':[b,c]})
        self.assertEqual((r['lostCommonPairs'],r['gainedCommonPairs']),(2,2))
        self.assertEqual((len(r['splits']),len(r['merges'])),(2,2))


    def test_pure_swap_display(self):
        from eda_pair.inspector import swap_pair
        r=explain({'x':[a,b],'y':[c,d]},{'x':[a,d],'y':[b,c]})
        self.assertIn("↔",swap_pair(r))
        self.assertIsNone(swap_pair(explain({'x':[a,b]},{'y':[a,b]})))
        self.assertIsNone(swap_pair(explain({'x':[a,b]},{'x':[a,c]})))
