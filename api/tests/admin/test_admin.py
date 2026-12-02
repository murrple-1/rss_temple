from typing import ClassVar

from django.contrib import admin
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from api.models import (
    AlternateFeedURL,
    DuplicateFeedSuggestion,
    Feed,
    FeedEntry,
    SubscribedFeedUserMapping,
    User,
    UserCategory,
)
from api.tests.utils import disable_silk


@disable_silk()
class AdminTestCase(TestCase):
    superuser: ClassVar[User]
    user1: ClassVar[User]
    user2: ClassVar[User]
    feed: ClassVar[Feed]
    feed_entry: ClassVar[FeedEntry]

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.superuser = User.objects.create_superuser("admin@test.com", "password")
        cls.user1 = User.objects.create_user("test1@test.com", None)
        cls.user2 = User.objects.create_user("test2@test.com", None)

        cls.feed = Feed.objects.create(
            feed_url="http://example.com/rss.xml",
            title="Sample Feed",
            home_url="http://example.com",
            published_at=timezone.now(),
            updated_at=None,
            db_updated_at=None,
        )

        for i in range(3):
            feed_entry = FeedEntry.objects.create(
                feed=cls.feed,
                published_at=timezone.now(),
                title=f"Title {i}",
                url=f"http://example.com/entry{i}.html",
                content="<p>Content</p>",
                author_name="John Doe",
                db_updated_at=None,
            )
        cls.feed_entry = feed_entry

        for user in (cls.user1, cls.user2):
            SubscribedFeedUserMapping.objects.create(user=user, feed=cls.feed)

        user_category = UserCategory.objects.create(user=cls.user1, text="Category")
        user_category.feeds.add(cls.feed)

    def setUp(self):
        super().setUp()

        self.client.force_login(AdminTestCase.superuser)

    def _request(self):
        request = RequestFactory().get("/admin/")
        request.user = AdminTestCase.superuser
        return request

    def test_feed_admin_counts(self):
        # 2 subscribers and 3 entries: the counts must not multiply each other
        model_admin = admin.site.get_model_admin(Feed)
        feed = model_admin.get_queryset(self._request()).get(
            uuid=AdminTestCase.feed.uuid
        )

        self.assertEqual(model_admin.subscribed_user_set__count(feed), 2)
        self.assertEqual(model_admin.feed_entries__count(feed), 3)

    def test_feed_admin_counts_empty(self):
        empty_feed = Feed.objects.create(
            feed_url="http://example.com/empty/rss.xml",
            title="Empty Feed",
            home_url="http://example.com",
            published_at=timezone.now(),
            updated_at=None,
            db_updated_at=None,
        )

        model_admin = admin.site.get_model_admin(Feed)
        feed = model_admin.get_queryset(self._request()).get(uuid=empty_feed.uuid)

        self.assertEqual(model_admin.subscribed_user_set__count(feed), 0)
        self.assertEqual(model_admin.feed_entries__count(feed), 0)

    def test_user_admin_counts(self):
        model_admin = admin.site.get_model_admin(User)
        queryset = model_admin.get_queryset(self._request())

        self.assertEqual(
            model_admin.subscribed_feeds__count(
                queryset.get(uuid=AdminTestCase.user1.uuid)
            ),
            1,
        )
        self.assertEqual(
            model_admin.subscribed_feeds__count(
                queryset.get(uuid=AdminTestCase.superuser.uuid)
            ),
            0,
        )

    def test_user_category_admin_counts(self):
        model_admin = admin.site.get_model_admin(UserCategory)
        user_category = model_admin.get_queryset(self._request()).get(
            user=AdminTestCase.user1
        )

        self.assertEqual(model_admin.feeds__count(user_category), 1)

    def test_changelist_pages(self):
        # renders every list column, and the sort on each annotated count
        for model in admin.site._registry:
            url = reverse(
                f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist"
            )
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

        for url, column, annotation in (
            (
                reverse("admin:api_feed_changelist"),
                "subscribed_user_set__count",
                "_subscribed_user_set_count",
            ),
            (
                reverse("admin:api_feed_changelist"),
                "feed_entries__count",
                "_feed_entries_count",
            ),
            (
                reverse("admin:api_user_changelist"),
                "subscribed_feeds__count",
                "_subscribed_feeds_count",
            ),
            (
                reverse("admin:api_usercategory_changelist"),
                "feeds__count",
                "_feeds_count",
            ),
        ):
            response = self.client.get(url)
            index = response.context["cl"].list_display.index(column)
            for o, expected_order_by in (
                (str(index), annotation),
                (f"-{index}", f"-{annotation}"),
            ):
                with self.subTest(url=url, o=o):
                    response = self.client.get(url, {"o": o})
                    self.assertEqual(response.status_code, 200)
                    # the changelist ignores `o` for a column it can't sort by,
                    # so check the ordering it actually applied
                    self.assertEqual(
                        response.context["cl"].queryset.query.order_by[0],
                        expected_order_by,
                    )

    def test_change_pages(self):
        # `FeedAdmin` and `FeedEntryAdmin` reorder fields by position, and assert
        # what is there: adding a model field can break these pages
        for url in (
            reverse("admin:api_feed_change", args=(AdminTestCase.feed.uuid,)),
            reverse(
                "admin:api_feedentry_change", args=(AdminTestCase.feed_entry.uuid,)
            ),
            reverse("admin:api_user_change", args=(AdminTestCase.user1.uuid,)),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_duplicate_feed_suggestion_actions(self):
        for action, expected_duplicate_index in (
            ("convert_duplicate_feed1_to_alternate_feed_url", 0),
            ("convert_duplicate_feed2_to_alternate_feed_url", 1),
        ):
            with self.subTest(action=action):
                feed_a = Feed.objects.create(
                    feed_url=f"http://example.com/{action}/a/rss.xml",
                    title="Feed A",
                    home_url="http://example.com",
                    published_at=timezone.now(),
                    updated_at=None,
                    db_updated_at=None,
                )
                feed_b = Feed.objects.create(
                    feed_url=f"http://example.com/{action}/b/rss.xml",
                    title="Feed B",
                    home_url="http://example.com",
                    published_at=timezone.now(),
                    updated_at=None,
                    db_updated_at=None,
                )
                # the model requires `feed1_id >= feed2_id`
                feed1, feed2 = sorted(
                    (feed_a, feed_b), key=lambda f: f.uuid, reverse=True
                )

                dfs = DuplicateFeedSuggestion.objects.create(feed1=feed1, feed2=feed2)

                response = self.client.post(
                    reverse("admin:api_duplicatefeedsuggestion_changelist"),
                    {
                        "action": action,
                        "_selected_action": [str(dfs.uuid)],
                    },
                )
                self.assertEqual(response.status_code, 302)

                duplicate_feed, original_feed = (
                    (feed1, feed2) if expected_duplicate_index == 0 else (feed2, feed1)
                )

                self.assertFalse(Feed.objects.filter(uuid=duplicate_feed.uuid).exists())
                self.assertTrue(Feed.objects.filter(uuid=original_feed.uuid).exists())
                self.assertTrue(
                    AlternateFeedURL.objects.filter(
                        feed_url=duplicate_feed.feed_url, feed=original_feed
                    ).exists()
                )
