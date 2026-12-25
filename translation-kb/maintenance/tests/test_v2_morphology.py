import unittest

from kb.morphology import normalize_text, normalize_token, normalize_tokens
from kb.wordstudy import FORMS


class TestMorphology(unittest.TestCase):
    def test_legacy_word_families(self):
        for form, root in FORMS.items():
            self.assertEqual(normalize_token(form.upper()), root)
        self.assertEqual(normalize_tokens("Prayed, led; loves—mercies!"),
                         ("pray", "lead", "love", "mercy"))

    def test_kjv_and_regular_endings(self):
        self.assertEqual(normalize_text(
            "Thou thee ye thy thine art wast wert hast hath dost doth shalt wilt "
            "spake saith cometh goeth maketh knoweth walketh suffereth "
            "believest givest loveth heareth seekest hold"),
            "you you you your your are were were has has does does shall will "
            "speak say come go make know walk suffer believe give love hear seek hold")

    def test_compounds_and_punctuation(self):
        self.assertEqual(normalize_token("lovingkindness"), "loving kindness")
        result = normalize_text("Verily, unto thee: lovingkindness; forasmuch as it’s good.")
        self.assertEqual(result, "truly to you loving kindness because as it's good")
        self.assertEqual(normalize_text(result), result)
        self.assertEqual(normalize_tokens("…！"), ())

    def test_no_blind_suffix_removal(self):
        words = ("breath death health wealth earth faith truth path wrath strength youth mouth "
                 "south north best rest test west chest nest harvest forest tempest priest feast "
                 "beast honest guest interest request tallest fastest teeth beneath Elizabeth")
        self.assertEqual(normalize_text(words), words.lower())

    def test_british_spellings(self):
        self.assertEqual(normalize_text(
            "armour honour favour saviour labour behaviour colour flavour neighbour counsellor "
            "counselled traveller fulfil judgement acknowledgement defence offence plough sepulchre"),
            "armor honor favor savior labor behavior color flavor neighbor counselor "
            "counseled traveler fulfill judgment acknowledgment defense offense plow sepulcher")
