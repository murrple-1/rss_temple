import uuid as uuid_
from typing import Any, cast

from django.http.response import HttpResponseBase
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from api.models import (
    FeedSubscriptionProgressEntry,
    FeedSubscriptionProgressEntryDescriptor,
    User,
)


class FeedSubscriptionProgressView(APIView):
    def dispatch(self, *args: Any, **kwargs: Any) -> HttpResponseBase:
        kwargs["uuid"] = uuid_.UUID(kwargs["uuid"])
        return super().dispatch(*args, **kwargs)

    @extend_schema(
        summary="Check on the progress of your subscription queue entry",
        description="Check on the progress of your subscription queue entry",
        responses=inline_serializer(
            "FeedSubscriptionProgressSerializer",
            {
                "totalCount": serializers.IntegerField(),
                "finishedCount": serializers.IntegerField(),
                "failedCount": serializers.IntegerField(),
                "failedFeeds": inline_serializer(
                    "FeedSubscriptionProgressFailedFeedSerializer",
                    {
                        "feedUrl": serializers.URLField(),
                        "title": serializers.CharField(allow_null=True),
                    },
                    many=True,
                ),
            },
        ),
    )
    def get(self, request: Request, *, uuid: uuid_.UUID):
        feed_subscription_progress_entry: FeedSubscriptionProgressEntry
        try:
            feed_subscription_progress_entry = (
                FeedSubscriptionProgressEntry.objects.get(
                    uuid=uuid, user=cast(User, request.user)
                )
            )
        except FeedSubscriptionProgressEntry.DoesNotExist:
            raise NotFound("progress not found")

        progress_statuses = list(
            FeedSubscriptionProgressEntryDescriptor.objects.filter(
                feed_subscription_progress_entry=feed_subscription_progress_entry
            ).values_list("is_finished", "is_failed", "feed_url", "custom_feed_title")
        )

        total_count = len(progress_statuses)

        finished_count = sum(1 for is_finished, *_ in progress_statuses if is_finished)

        failed_feeds = [
            {"feedUrl": feed_url, "title": custom_feed_title}
            for _, is_failed, feed_url, custom_feed_title in progress_statuses
            if is_failed
        ]

        ret_obj: dict[str, Any] = {
            "totalCount": total_count,
            "finishedCount": finished_count,
            "failedCount": len(failed_feeds),
            "failedFeeds": failed_feeds,
        }
        if (
            feed_subscription_progress_entry.status
            == FeedSubscriptionProgressEntry.NOT_STARTED
        ):
            ret_obj["state"] = "notstarted"
        elif (
            feed_subscription_progress_entry.status
            == FeedSubscriptionProgressEntry.STARTED
        ):
            ret_obj["state"] = "started"
        else:
            ret_obj["state"] = "finished"

        return Response(ret_obj)
