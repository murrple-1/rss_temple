import datetime
import logging
from typing import Any, ClassVar
from unittest.mock import Mock, patch

from django.test import TestCase, tag
from django.utils import timezone

from api.models import Feed, FeedEntry
from api.tasks.extract_top_images import extract_top_images
from api.tests import TestFileServerTestCase
from api.tests.utils import db_migrations_state, generate_top_image_pages


class TaskTestCase(TestFileServerTestCase):
    old_app_logger_level: ClassVar[int]
    old_django_logger_level: ClassVar[int]

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.old_app_logger_level = logging.getLogger("rss_temple").getEffectiveLevel()
        cls.old_django_logger_level = logging.getLogger("django").getEffectiveLevel()

        logging.getLogger("rss_temple").setLevel(logging.CRITICAL)
        logging.getLogger("django").setLevel(logging.CRITICAL)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()

        logging.getLogger("rss_temple").setLevel(cls.old_app_logger_level)
        logging.getLogger("django").setLevel(cls.old_django_logger_level)

    def setUp(self):
        super().setUp()

        # the entries reference `Language` rows, which a live-server test class
        # that ran earlier may have flushed
        db_migrations_state()

    @tag("slow")
    def test_extract_top_images(self):
        now = timezone.now()

        feed = Feed.objects.create(
            feed_url=f"{TaskTestCase.live_server_url}/rss.xml",
            title="Sample Feed",
            home_url=TaskTestCase.live_server_url,
            published_at=now + datetime.timedelta(days=-1),
            updated_at=None,
            db_updated_at=None,
        )

        for i, url, lang, title, content in generate_top_image_pages(
            TaskTestCase.live_server_url
        ):
            FeedEntry.objects.create(
                feed=feed,
                published_at=now + datetime.timedelta(days=-i),
                title=title,
                url=url,
                content=content,
                author_name="John Doe",
                db_updated_at=None,
                is_archived=False,
                language_id=lang,
            )

        FeedEntry.objects.create(
            feed=feed,
            published_at=now + datetime.timedelta(days=-100),
            title="Title",
            url=f"{TaskTestCase.live_server_url}/site/entry_notexist.html",
            content="<p>Content</p>",
            author_name="John Doe",
            db_updated_at=None,
            is_archived=False,
        )

        count = extract_top_images(
            FeedEntry.objects.select_related("language").all(), 3, 2000, 256, 256, -1, 5
        )

        self.assertEqual(
            FeedEntry.objects.filter(has_top_image_been_processed=False).count(), 0
        )
        self.assertEqual(
            FeedEntry.objects.filter(has_top_image_been_processed=True).count(), count
        )
        self.assertGreater(FeedEntry.objects.filter(top_image_src="").count(), 0)
        self.assertLess(
            FeedEntry.objects.filter(top_image_src="").count(),
            FeedEntry.objects.count(),
        )
        self.assertEqual(
            FeedEntry.objects.exclude(top_image_processing_attempt_count=0).count(),
            0,
        )


@patch("api.tasks.extract_top_images.extract_top_image_src")
class TaskNoFetchTestCase(TestCase):
    feed: ClassVar[Feed]
    other_feed: ClassVar[Feed]

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.feed = Feed.objects.create(
            feed_url="http://example.com/rss.xml",
            title="Sample Feed",
            home_url="http://example.com",
            published_at=timezone.now(),
            updated_at=None,
            db_updated_at=None,
        )

        # the same article URL can appear in more than one feed
        cls.other_feed = Feed.objects.create(
            feed_url="http://example.com/other/rss.xml",
            title="Other Sample Feed",
            home_url="http://example.com",
            published_at=timezone.now(),
            updated_at=None,
            db_updated_at=None,
        )

    def _create_feed_entry(
        self, url: str, feed: Feed | None = None, **kwargs: Any
    ) -> FeedEntry:
        return FeedEntry.objects.create(
            feed=feed or TaskNoFetchTestCase.feed,
            published_at=timezone.now(),
            title="Title",
            url=url,
            content="<p>Content</p>",
            author_name="John Doe",
            db_updated_at=None,
            **kwargs,
        )

    def _extract_top_images(self, feed_entry: FeedEntry) -> int:
        with patch("api.tasks.extract_top_images._logger"):
            return extract_top_images(
                FeedEntry.objects.filter(uuid=feed_entry.uuid), 3, 2000, 256, 256, -1, 5
            )

    def test_already_processed(self, extract_top_image_src: Mock):
        feed_entry = self._create_feed_entry(
            "http://example.com/entry1.html",
            has_top_image_been_processed=True,
            top_image_src="https://example.com/image.png",
        )

        self.assertEqual(self._extract_top_images(feed_entry), 1)

        extract_top_image_src.assert_not_called()
        feed_entry.refresh_from_db()
        self.assertEqual(feed_entry.top_image_src, "https://example.com/image.png")

    def test_copies_from_processed_entry_with_same_url(
        self, extract_top_image_src: Mock
    ):
        self._create_feed_entry(
            "http://example.com/entry1.html",
            feed=TaskNoFetchTestCase.other_feed,
            has_top_image_been_processed=True,
            top_image_src="https://example.com/image.png",
        )
        feed_entry = self._create_feed_entry("http://example.com/entry1.html")

        self.assertEqual(self._extract_top_images(feed_entry), 1)

        extract_top_image_src.assert_not_called()
        feed_entry.refresh_from_db()
        self.assertTrue(feed_entry.has_top_image_been_processed)
        self.assertEqual(feed_entry.top_image_src, "https://example.com/image.png")

    def test_copies_attempts_from_unprocessed_entry_with_same_url(
        self, extract_top_image_src: Mock
    ):
        # another entry with the same URL has already failed twice: take its
        # attempt count instead of fetching again, and don't count it as done
        self._create_feed_entry(
            "http://example.com/entry1.html",
            feed=TaskNoFetchTestCase.other_feed,
            has_top_image_been_processed=False,
            top_image_processing_attempt_count=2,
        )
        feed_entry = self._create_feed_entry("http://example.com/entry1.html")

        self.assertEqual(self._extract_top_images(feed_entry), 0)

        extract_top_image_src.assert_not_called()
        feed_entry.refresh_from_db()
        self.assertFalse(feed_entry.has_top_image_been_processed)
        self.assertEqual(feed_entry.top_image_processing_attempt_count, 2)

    def test_ignores_entries_with_other_urls(self, extract_top_image_src: Mock):
        extract_top_image_src.return_value = "https://example.com/image2.png"

        self._create_feed_entry(
            "http://example.com/entry1.html",
            feed=TaskNoFetchTestCase.other_feed,
            has_top_image_been_processed=True,
            top_image_src="https://example.com/image1.png",
        )
        feed_entry = self._create_feed_entry("http://example.com/entry2.html")

        self.assertEqual(self._extract_top_images(feed_entry), 1)

        extract_top_image_src.assert_called_once()
        feed_entry.refresh_from_db()
        self.assertTrue(feed_entry.has_top_image_been_processed)
        self.assertEqual(feed_entry.top_image_src, "https://example.com/image2.png")

    def test_content_already_has_image(self, extract_top_image_src: Mock):
        feed_entry = self._create_feed_entry("http://example.com/entry1.html")
        FeedEntry.objects.filter(uuid=feed_entry.uuid).update(
            content='<p><img src="https://example.com/inline.png"></p>'
        )

        self.assertEqual(self._extract_top_images(feed_entry), 1)

        extract_top_image_src.assert_not_called()
        feed_entry.refresh_from_db()
        self.assertTrue(feed_entry.has_top_image_been_processed)
        self.assertEqual(feed_entry.top_image_src, "")
