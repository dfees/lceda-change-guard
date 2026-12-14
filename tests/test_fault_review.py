import unittest
from test_net_trace import graph, trace_group
from eda_pair.fault_review import endpoints, LIMIT


def traced(a, b):
    return trace_group(a, b, "J1", [dict(board="one",ref="J1",area="component",field="value")])


class EndpointTests(unittest.TestCase):
    def test_direct_and_cross_page(self):
        a = graph({"N":"J1.1 R1.1 U7.2","M":"R1.2 U8.3","Z":"U8.4 U9.5"},page2=["U8"])
        routes, _, total = endpoints(traced(a,a))
        self.assertEqual(total, 2)
        self.assertEqual([r["target"] for r in routes], ["U7.2","U8.3"])
        self.assertTrue(routes[1]["path"]["crossPage"])
        self.assertEqual(routes[1]["index"], 2)

    def test_changed_endpoint(self):
        a = graph({"N":"J1.1 U1.1","M":"U1.2"})
        b = graph({"N":"U1.1","M":"J1.1 U1.2"})
        routes, _, _ = endpoints(traced(a,b))
        self.assertEqual({(r["relation"],r["target"]) for r in routes},
                         {("原连接移除","U1.1"),("新增同网","U1.2")})

    def test_boundary_and_identity(self):
        a = graph({"GND":"J1.1 U8.2"})
        self.assertFalse(endpoints(traced(a,a))[0])
        b = graph({"X":"J1.1 U8.2"})
        c = graph({"X":"J1.1 U8.2"},different="U8")
        self.assertFalse(endpoints(traced(b,c))[0])

    def test_limit(self):
        a = graph({"X":"J1.1 "+" ".join(f"U{i}.1" for i in range(18))})
        routes, warnings, total = endpoints(traced(a,a))
        self.assertEqual((len(routes),total), (LIMIT,18))
        self.assertTrue(warnings)


class DiagramTests(unittest.TestCase):
    def test_graph_escaping(self):
        from eda_pair.fault_review import path_html, diagram
        a = graph({"<script>":"J1.1 R1.1","NODE":"R1.2 U8.2"})
        route = endpoints(traced(a,a))[0][0]
        self.assertIn("R1.1 ┄ R1.2",diagram(route))
        self.assertNotIn("<script>",path_html(route))
        self.assertIn("&lt;script&gt;",path_html(route))

    def test_stale_route_does_not_jump(self):
        from unittest.mock import Mock
        from eda_pair.fault_review import select_route
        view = Mock(entries=[{}])
        self.assertFalse(select_route(view,dict(role="before",index=0,path={"nodes":[]})))
        view.jump.assert_not_called()


class SymptomTests(unittest.TestCase):
    def setUp(self):
        self.risk = dict(board="one",ref="J1",level="P2",module="interface",kind="swd",
                         codes=["swap"],reasons=["swap"],action="check")
        self.trace = traced(graph({"N":"J1.1 U7.1"}),graph({"N":"J1.1 U7.2"}))

    def test_swapped_interface(self):
        from eda_pair.fault_review import infer, section
        for kind in ("swd","i2c","spi","uart"):
            result = infer(dict(self.risk,kind=kind), self.trace, [])
            self.assertEqual(result["status"],"conditional")
            self.assertIn("未验证", section(result))
            self.assertEqual(result["actualFailure"],"not_verified")

    def test_insufficient(self):
        from eda_pair.fault_review import infer
        for update in (dict(level="NA"),dict(kind="unknown"),dict(codes=[])):
            self.assertFalse(infer(dict(self.risk,**update),self.trace,[])["symptom"])

    def test_no_cross_board(self):
        from eda_pair.fault_review import infer
        n = dict(board="two",refs=["J1"],code="rc_product",fact="sample")
        risk = dict(self.risk,kind="sampling")
        self.assertFalse(infer(risk,self.trace,[n])["symptom"])
        n["board"]="one"
        self.assertIn("读数",infer(risk,self.trace,[n])["symptom"])

    def test_rail_has_no_chip_fanout(self):
        from eda_pair.fault_review import infer
        a = graph({"3V3":"J1.1 U7.1"})
        n = dict(board="one",refs=["J1"],code="parallel_caps",check="check",
                 estimate=dict(status="comparable",rail="3V3",ground="GND",before="5",after="2"))
        result = infer(dict(self.risk,kind="power"), traced(a,a), [n])
        self.assertFalse(result["routes"])
        self.assertIn("跌落",result["symptom"])
        n["estimate"]["status"]="not_comparable"
        self.assertFalse(infer(dict(self.risk,kind="power"),traced(a,a),[n])["symptom"])
