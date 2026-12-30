import unittest
from eda_pair.decision_view import metrics


class Bars(unittest.TestCase):
    def bars(self, *items):
        return list(metrics(dict(recommendations=dict(decisions=dict(enumerate(items))))))

    def test_scale_independent(self):
        actual = self.bars(dict(margin="0.1",mW="5"),dict(margin="0.5",mW="2"))
        self.assertEqual(actual, [("margin",0,0.2),("margin",1,1.0),("mW",0,1.0),("mW",1,0.4)])

    def test_boundary(self):
        self.assertEqual(self.bars(dict(margin="0")), [("margin",0,0)])

    def test_unknown_power_not_zero(self):
        actual = self.bars(dict(margin="1",mW="2"),dict(margin="1"))
        self.assertEqual(actual, [("margin",0,1), ("margin",1,1)])

    def test_empty(self):
        self.assertEqual(self.bars(), [])
