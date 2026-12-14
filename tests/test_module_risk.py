"""Synthetic modules and priorities. No real snapshots."""
from test_schematic_pair import sample
import unittest
from eda_pair.module_risk import assess, signal
from eda_pair.local_report import risk_table


def node(ref,pin,net,name=None):
    return dict(ref=ref,pin=pin,net=net,name=name or pin,page="signals")


def pin(num,before,after,old,new,target="U5",alias=None):
    def item(net,peer):
        a,b=node("J9",num,net),node(target,peer,net,alias)
        return dict(status="observed",seed=a,paths=[dict(depth=0,nodes=[a,b])])
    moved=old!=new
    return dict(pin=num,delta="members" if moved else ("stable" if before==after else "rename"),
                before=item(before,old),after=item(after,new),
                lost=[target+"."+old] if moved else [],gained=[target+"."+new] if moved else [],rebound=[])


def exchange(a="SWCLK",b="SWDIO"):
    return [pin("1",a,b,"11","22"),pin("2",b,a,"22","11")]


def marks(pins):
    def board(role):
        return dict(status="located",pins=[dict(number=p["pin"],schematic=p[role]["seed"]["net"],
             pcb=p["before"]["seed"]["net"],status="same_label" if role=="before" else "different_label") for p in pins])
    return [board("before"),board("after")]


def rate(pins,pcb=None,ref="J9",rows=(),notes=(),outside=True,omitted=0):
    return assess(dict(board="board",ref=ref,outside=outside),
                  dict(status="scoped" if pins else "no_seed",pins=pins,omitted=omitted),
                  rows,notes,pcb or [{},{}])


class RankingTests(unittest.TestCase):
    def test_swd_swap_corroborated(self):
        rows=exchange()
        result=rate(rows,marks(rows))
        self.assertEqual((result["level"],result["kind"]),("P1","swd"))
        self.assertIn("pin_conflict",result["codes"])
        self.assertNotIn("decision",result)
        self.assertIn("PCB",str(result["facts"]))

    def test_no_pcb_no_p1(self):
        rows=exchange()
        self.assertEqual(rate(rows)["level"],"P2")
        pcb=marks(rows)
        pcb[1]["pins"].pop()
        self.assertNotIn("pin_conflict",rate(rows,pcb)["codes"])
        pcb=marks(rows)
        pcb[0]["pins"][0]["pcb"]="ALT"
        self.assertNotEqual(rate(rows,pcb)["level"],"P1")

    def test_swap_needs_real_endpoint_exchange(self):
        rows=exchange()
        rows[0]["lost"]=["U5.3"]
        self.assertNotEqual(rate(rows,marks(rows))["level"],"P1")
        for p in rows:
            p.update(delta="rename",lost=[],gained=[])
        self.assertNotIn("swap",rate(rows)["codes"])

    def test_protocol_pairs(self):
        for a,b,family in [("USART1_TX","USART1_RX","uart"),("SDA","SCL","i2c"),
                           ("PA1/SWCLK","PA2/SWDIO","swd")]:
            p=exchange(a,b)
            self.assertEqual(rate(p,marks(p))["kind"],family)
        p=[pin(str(i),n,n,str(i),str(i)) for i,n in enumerate(("MISO","MOSI","SCLK"))]
        self.assertEqual(rate(p)["kind"],"spi")
        self.assertEqual(rate(p[:2])["kind"],"unknown")

    def test_no_bus_name_guess(self):
        self.assertEqual(rate(exchange("UART2_TX","UART3_RX"))["kind"],"unknown")
        self.assertEqual(rate(exchange("SPI_RX","SPI_TX"))["kind"],"unknown")
        for key in ("NOTSWCLK","TX_ENABLE","STX","SCL_AUX","SIGNAL/SDA"):
            self.assertIsNone(signal(key))
        rows=exchange()
        rows[0]["after"]["paths"][0]["nodes"][-1]["ref"]="U99"
        self.assertEqual(rate(rows)["kind"],"unknown")
        self.assertEqual(rate(rows)["level"],"P2")

    def test_one_signal_or_indirect_is_weak(self):
        rows=exchange()
        self.assertEqual(rate(rows[:1])["kind"],"unknown")
        rows[0]["after"]["paths"][0]["depth"]=1
        self.assertEqual(rate(rows)["kind"],"unknown")

    def test_power_needs_both_rails(self):
        rows=[pin("1","VDD","VDD","5","5"),pin("2","GND","GND","6","6")]
        self.assertEqual(rate(rows,ref="C3")["kind"],"power")
        self.assertEqual(rate(rows,ref="R3")["kind"],"unknown")
        self.assertEqual(rate(rows[:1],ref="C3")["kind"],"unknown")

    def test_sampling_needs_rc_and_analog_pin(self):
        nodes=[pin("1","AIN2","AIN2","9","9",alias="OUT")]
        rc=[dict(refs=["R8","C5"],code="rc_product",fact="R8 to C5")]
        self.assertEqual(rate(nodes,notes=rc,ref="R8")["kind"],"unknown")
        nodes[0]["after"]["paths"].append(dict(depth=0,nodes=[node("R8","1","AIN2"),node("C5","1","AIN2")]))
        self.assertEqual(rate(nodes,notes=rc,ref="R8")["kind"],"sampling")
        self.assertEqual(rate(nodes,ref="R8")["kind"],"unknown")

    def test_empty_or_inconsistent(self):
        self.assertEqual(rate([])["level"],"NA")
        rows=exchange()
        self.assertEqual(rate(rows,marks(rows),omitted=1)["level"],"NA")
        rows[0]["delta"]="identity_changed"
        self.assertEqual(rate(rows,marks(rows))["level"],"NA")

    def test_priority_does_not_require_violation(self):
        rows=[pin("1","VDD","VDD","1","1"),pin("2","0V","0V","2","2")]
        delta=dict(area="component",ref="C5",field="value",before="1nF",after="1000pF")
        self.assertEqual(rate(rows,ref="C5",rows=[delta],outside=False)["level"],"P3")
        delta.update(after="1uF")
        self.assertEqual(rate(rows,ref="C5",rows=[delta],outside=False)["level"],"P2")

    def test_escape(self):
        result=rate(exchange())
        result["board"]="<script>"
        self.assertNotIn("<script>",risk_table([result]))
