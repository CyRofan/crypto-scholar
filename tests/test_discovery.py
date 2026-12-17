import unittest
import test_harness as f
import harness


class Discovery(unittest.TestCase):
    def test_before_offer(self):
        p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        draft = dict(
            op="topic_draft", id="T01@1", title="test", file="t.md", author="alice", perspective="theory"
        )
        p.commit(draft)
        p.reject(draft)
        packet = harness.pack(p.base, p.name, "novelty", target=draft["id"])
        self.assertEqual(packet["allowed_files"], ["t.md"])
        self.assertIn("alice", packet["excluded_contexts"])
        value = harness.pack(p.base, p.name, "significance", target=draft["id"])
        self.assertEqual(value["allowed_files"], ["t.md"])

    def test_map(self):
        p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        p.commit(dict(op="scope", domain="密码学", user="test"))
        event = dict(
            op="research_map",
            version="v1",
            file="map.md",
            axes=["theory"],
            omitted=dict(problem="narrow", construction="narrow", engineering="narrow"),
        )
        p.reject(dict(event, omitted={}))
        p.commit(event)
        draft = dict(
            op="topic_draft", id="T01@1", title="Ａ－B", perspective="theory", author="a", file="1.md"
        )
        p.reject(dict(draft, perspective="engineering"))
        p.commit(draft)
        p.commit(dict(event, version="v2", file="map2.md"))
        p.commit(dict(draft, id="T02@1", title="a b", file="2.md"))
        plan = harness.plan(p.base, p.name)
        self.assertEqual(plan["discovery"]["duplicates"], {"T02@1": ["T01@1"]})
        self.assertEqual([t["target"] for t in plan["tasks"] if t["role"] == "scout"], ["theory"])
        p.commit(
            dict(
                event,
                version="empty",
                axes=[],
                omitted=dict(event["omitted"], theory="closed"),
                empty_reason="no viable ideas",
            )
        )
        self.assertEqual(harness.plan(p.base, p.name)["stage"], "empty_map")
