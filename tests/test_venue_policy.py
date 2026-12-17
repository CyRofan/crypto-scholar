import unittest
import test_harness  # noqa: F401 - initializes the tools import path
from checks import venue_policy


class Venue(unittest.TestCase):
    def test_dates(self):
        now = "2026-12-17T12:00:00+08:00"
        rule = dict(
            url="https://example.org",
            locator="p1",
            checked="2026-12-15",
            confirmed=True,
            compatible=True,
            value="allowed",
        )
        v = dict(
            kind="conference",
            identity="A 2030",
            track="main",
            stage="submission",
            pages=12,
            anonymous=True,
            sections=[],
            deadline="2030-01-01T00:00:00+00:00",
            rules=dict.fromkeys(
                "scope registration format length content anonymity ai dual fees".split(), rule
            ),
            **{"class": "article"},
        )
        venue_policy(v, now)
        venue_policy(dict(v, kind="journal", deadline="rolling"), now)
        for bad in [
            dict(deadline=now),
            dict(deadline="rolling"),
            dict(rules=dict(v["rules"], ai=dict(rule, compatible=False))),
        ]:
            with self.assertRaises(ValueError):
                venue_policy(dict(v, **bad), now)
        from checks import rank_venues

        def candidate(policy):
            return dict(policy=policy, scores=[4] * 5, reasons=["evidence"] * 5)

        closed = dict(v, identity="closed", registration_deadline=now)
        paid = dict(v, identity="paid", fee=dict(currency="USD", amount=20))
        pool = dict(candidates=[candidate(x) for x in (closed, v, paid)])
        self.assertEqual(rank_venues(pool, now)["primary"], "paid")
        self.assertIsNone(rank_venues(dict(pool, only="closed"), now)["primary"])
        self.assertIsNone(
            rank_venues(dict(pool, ceiling=dict(currency="USD", amount=10)), now)["primary"]
        )
        from profile_fixture import profile
        from checks import submission_profile

        submission_profile(v, profile(), now)
        for invalid in [
            profile(ai_policy="prohibited"),
            profile(mandatory="known"),
            profile(template_files={"a.cls": "broken"}),
        ]:
            with self.assertRaises(ValueError):
                submission_profile(v, invalid, now)
