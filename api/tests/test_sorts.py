from typing import Callable, ClassVar, TypedDict

from django.db.models import QuerySet
from django.db.models.manager import BaseManager
from django.test import TestCase

from api import sorts
from api.models import Feed, FeedEntry, User, UserCategory
from query_utils import sort as sortutils


class AllSortsTestCase(TestCase):
    user: ClassVar[User]

    class _Trial(TypedDict):
        get_queryset: Callable[[], BaseManager | QuerySet]

    TRIALS: dict[str, _Trial] = {
        "usercategory": {
            "get_queryset": lambda: UserCategory.objects,
        },
        "feed": {
            "get_queryset": lambda: Feed.annotate_search_vectors(
                Feed.annotate_subscription_data(
                    Feed.objects.all(), AllSortsTestCase.user
                ),
                "english",
            ),
        },
        "feedentry": {
            "get_queryset": lambda: FeedEntry.annotate_search_vectors(
                FeedEntry.annotate_user_data(
                    FeedEntry.objects.all(), AllSortsTestCase.user
                ),
                "english",
            ),
        },
    }

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.user = User.objects.create_user("test_searches@test.com", None)

    def test_run(self):
        self.assertEqual(len(AllSortsTestCase.TRIALS), len(sorts.sort_configs))

        for key, trial_dict in AllSortsTestCase.TRIALS.items():
            with self.subTest(key=key):
                sorts_dict = sorts.sort_configs[key]

                sort_keys = sorts_dict.keys()

                sort_list = sortutils.to_sort_list(
                    key,
                    ",".join(f"{sort_key}:ASC" for sort_key in sort_keys),
                    False,
                    sorts.sort_configs,
                )

                order_by_args = sortutils.sort_list_to_order_by_args(
                    key, sort_list, sorts.sort_configs
                )

                result = list(trial_dict["get_queryset"]().order_by(*order_by_args))

                self.assertIsNotNone(result)


class DefaultSortTiebreakerTestCase(TestCase):
    def test_default_sort_ends_with_unique_key(self):
        # Without a unique last sort key, rows that tie on the other keys come back in an
        # unspecified order, so `skip`/`count` pages can repeat or miss rows.
        for object_name in sorts.sort_configs.keys():
            with self.subTest(object_name=object_name):
                sort_list = sortutils.to_sort_list(
                    object_name, None, True, sorts.sort_configs
                )
                self.assertEqual(sort_list[-1]["field_name"], "uuid")

    def test_client_sort_gets_uuid_tiebreaker(self):
        sort_list = sortutils.to_sort_list(
            "feedentry",
            "publishedAt:DESC,createdAt:DESC,updatedAt:DESC",
            True,
            sorts.sort_configs,
        )
        self.assertEqual(
            [s["field_name"] for s in sort_list],
            ["publishedAt", "createdAt", "updatedAt", "uuid"],
        )
