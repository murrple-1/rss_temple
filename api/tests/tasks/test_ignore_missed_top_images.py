import datetime

from django.test import TestCase
from django.utils import timezone

from api.models import Feed, FeedEntry
from api.tasks.ignore_missed_top_images import ignore_missed_top_images


class TaskTestCase(TestCase):
    def test_ignore_missed_top_images(self):
        now = timezone.now()

        feed = Feed.objects.create(
            feed_url="http://example.com/rss.xml",
            title="Sample Feed",
            home_url="http://example.com",
            published_at=now,
            updated_at=None,
            db_updated_at=None,
        )

        def create_feed_entry(
            i: int, db_created_at: datetime.datetime, processed: bool
        ) -> FeedEntry:
            return FeedEntry.objects.create(
                feed=feed,
                published_at=now,
                title=f"Title {i}",
                url=f"http://example.com/entry{i}.html",
                content="<p>Content</p>",
                author_name="John Doe",
                db_updated_at=None,
                has_top_image_been_processed=processed,
                top_image_src="https://example.com/image.png" if processed else "",
                db_created_at=db_created_at,
            )

        epoch = now - datetime.timedelta(days=7)

        old_unprocessed = create_feed_entry(
            1, epoch - datetime.timedelta(days=1), False
        )
        at_epoch_unprocessed = create_feed_entry(2, epoch, False)
        new_unprocessed = create_feed_entry(
            3, epoch + datetime.timedelta(days=1), False
        )
        old_processed = create_feed_entry(4, epoch - datetime.timedelta(days=1), True)

        with self.assertLogs("rss_temple.tasks.ignore_missed_top_images", "INFO") as cm:
            ignore_missed_top_images(epoch)

        self.assertEqual(
            cm.output,
            ["INFO:rss_temple.tasks.ignore_missed_top_images:updated 2 feed entries"],
        )

        for feed_entry, expected_processed, expected_src in (
            (old_unprocessed, True, ""),
            (at_epoch_unprocessed, True, ""),
            (new_unprocessed, False, ""),
            # already-processed entries keep their image
            (old_processed, True, "https://example.com/image.png"),
        ):
            with self.subTest(title=feed_entry.title):
                feed_entry.refresh_from_db()
                self.assertEqual(
                    feed_entry.has_top_image_been_processed, expected_processed
                )
                self.assertEqual(feed_entry.top_image_src, expected_src)
