import unittest
import test_harness
from checks import numeric


class Numeric(unittest.TestCase):
    def test_bounds(self):
        data = dict(
            left="(2*F+1)/2**45+2**-100",
            right="1/2",
            comparison="<",
            variables={"F": 2**43 + 9 * 2**32},
            unit="p",
            reference_unit="p",
            locator="eq1",
            domain="positive",
            rounding="exact",
            origin="table",
        )
        self.assertEqual(numeric(data)["verdict"], "fail")
        self.assertEqual(numeric(dict(data, left="(2*F+1)/(2**45*6/5)+2**-100"))["verdict"], "pass")
        self.assertEqual(numeric(dict(data, error="1/10"))["verdict"], "unknown")
        self.assertEqual(
            numeric(dict(data, left="1999/10000", comparison=">=", right="1/5"))["verdict"], "fail"
        )
        for bad in [dict(unit="B"), dict(left="open('x')"), dict(left="2**257"), dict(left="1/0")]:
            with self.assertRaises(ValueError):
                numeric(dict(data, **bad))

    def test_failure_is_durable(self):
        p = test_harness.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        p.select()
        p.one_round()
        p.sources()
        data = dict(
            left="1/2",
            right="1/2",
            comparison="<",
            variables={},
            unit="p",
            reference_unit="p",
            locator="eq1",
            domain="positive",
            rounding="exact",
            origin="table",
        )
        p.commit(dict(op="assertion", id="n1", claim="C01@1", formula=data, premises=["L03@2"]))
        p.reject(p.claim())
        self.assertEqual(p.read()["state"]["assertions"]["n1"]["result"]["verdict"], "fail")


class Tolerance(unittest.TestCase):
    def test_individual_limits(self):
        from checks import compare_output

        self.assertTrue(compare_output(b"1.01 2", b"1 2", "0.01")["match"])
        self.assertFalse(compare_output(b"1.0100001 2", b"1 2", "0.01")["match"])
        self.assertFalse(compare_output(b"NaN", b"NaN", "0.01")["match"])


class Directed(unittest.TestCase):
    def test_exp_ln(self):
        data = dict(
            left="1",
            right="3",
            transform="exp",
            comparison="<",
            unit="p",
            reference_unit="p",
            variables={},
            locator="1",
            domain="R",
            origin="table",
            rounding="outward",
        )
        self.assertEqual(numeric(data)["verdict"], "pass")
        self.assertEqual(numeric(dict(data, error="1"))["verdict"], "unknown")
        self.assertEqual(numeric(dict(data, transform="ln", right="0"))["verdict"], "fail")
        with self.assertRaises(ValueError):
            numeric(dict(data, basis="per attempt", reference_basis="per success"))
