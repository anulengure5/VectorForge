"""Checks for cleaning, coverage and reproducible selection. Run from project root."""
import unittest
from collections import Counter
from audit import clean, reason, sample


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.record = dict(id=12, name="The Coast", genres=["Adventure"], type="Scripted",
                           url="https://www.tvmaze.com/shows/12/example",
                           image=dict(medium="https://static.tvmaze.com/portrait.jpg"),
                           summary="<p>Two sisters &amp; their friends return to a <b>coastal</b> town "
                                   "after a mysterious event that changes their lives and reveals "
                                   "a hidden network of underwater caves.</p>",
                           premiered="2010-01-01", language="English")

    def test_filter(self):
        show = clean(self.record)
        self.assertNotIn("<",show["summary"])
        self.assertIn("sisters & their",show["summary"])
        self.assertIsNone(reason(show))
        for field, value in [("summary","Tiny."), ("summary","repeat "*50),
                             ("url","javascript:alert(1)"), ("poster",None), ("genres",[]),
                             ("language",None), ("premiered","2999-01-01"), ("premiered",None)]:
            self.assertIsNotNone(reason(dict(show,**{field:value})))

    def test_selection(self):
        rows = [dict(clean(self.record), id=i, language="A" if i<180 else "B",
                     genres=["Drama" if i%2 else "Comedy"]) for i in range(200)]
        small = sample(rows,60)
        self.assertEqual(small,sample(rows[::-1],60))
        self.assertEqual(len({s["id"] for s in small}),60)
        self.assertGreater(Counter(s["language"] for s in small)["B"],6)
        self.assertEqual(len(sample(rows,300)),len(rows))


if __name__ == "__main__":
    unittest.main()
