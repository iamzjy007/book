import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

import handoff


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""
          CREATE TABLE result(id,version);
          CREATE TABLE source_article(id,version,status);
          INSERT INTO source_article VALUES(1,'v','ready');
        """)
        self.item = dict(id=1, version='v', state='draft', draft=dict(
            id=1, version='v', source_sha256='h', title_zh='题名',
            groups=[[1,2]], paragraphs=[dict(n=1, zh='中文')], author_zh='', review_note='已查'))

    def test_versions_and_completion(self):
        self.assertEqual(handoff.counts(self.db), 0)
        self.db.execute(handoff.TABLE)
        self.db.execute("INSERT INTO handoff VALUES(1,'v','draft',?)", (json.dumps(self.item),))
        self.assertIsNone(handoff.get(self.db, 1, 'other'))
        self.assertEqual(handoff.counts(self.db), 1)
        self.db.execute("INSERT INTO result VALUES(1,'v')")
        self.assertEqual(handoff.counts(self.db), 0)

    def test_cross_line_group_and_missing_text(self):
        article = dict(id=1, source_sha256='h')
        handoff.validate(self.item, article, ['a','b'])
        self.assertEqual(handoff.review_context(self.item, [1])['groups'][0]['zh'], '中文')
        with self.assertRaises(ValueError):
            handoff.validate(self.item, article, ['a','b','c'])
        with self.assertRaises(ValueError):
            handoff.validate(self.item, dict(article, source_sha256='other'), ['a','b'])

    def test_grouped_draft_goes_directly_to_review(self):
        import translate_worker as kb
        article = dict(id=1, title='Title', source_sha256='h')
        self.item['draft']['model'] = 'archived'
        stages = []

        def capture(folder, phase, prompt, paragraphs, indices, author):
            stages.append(phase)
            self.assertIn('中文', prompt)
            self.assertEqual(list(indices), [0, 1])
            raise StopIteration

        with patch.object(kb, 'stage', capture), self.assertRaises(StopIteration):
            handoff.review(self.item, article, ['First line.', 'Second line.'], {}, Path('.'))
        self.assertEqual(stages, ['review'])
