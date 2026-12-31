import unittest

from tests import helpers  # noqa: F401
from tms import story


class StoryTests(unittest.TestCase):
    def test_any_director_answer_becomes_stageable(self):
        play = {"scenes": [{"set": "nowhere", "beats": [
            {"say": [2, 9], "cast": [{"id": "a", "do": "dance"}], "props": [{"item": "Soap", "with": "a"}]}]}]}
        fixed = story.repair(play, 3)
        self.assertEqual([n for s in fixed["scenes"] for b in s["beats"] for n in b["say"]], [1, 2, 3])
        self.assertEqual(fixed["scenes"][0]["set"], "road")
        beat = story.resolve(fixed)[0]
        self.assertEqual((beat["actors"][0]["do"], beat["actors"][0]["at"]), ("idle", "center"))
        self.assertEqual(beat["props"][0]["with"], "")

    def test_sentences(self):
        self.assertEqual(story.sentences("One; two. Three!"), ["One;", "two.", "Three!"])


if __name__ == "__main__":
    unittest.main()
