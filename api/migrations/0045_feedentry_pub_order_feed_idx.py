# Written by hand: on PostgreSQL the index is built CONCURRENTLY, so `api_feedentry` stays readable
# and writable while the (large) index builds. That needs `atomic = False`. Other databases (SQLite
# in the tests) use the plain operation.
#
# The old `-published_at` index (`api_feedent_publish_bdf95e_idx`) is dropped separately, in 0046,
# so that rolling back that drop does not also drop this index.

from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class AddIndexConcurrentlyIfPostgreSQL(AddIndexConcurrently):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_forwards(app_label, schema_editor, from_state, to_state)
        else:
            migrations.AddIndex.database_forwards(
                self, app_label, schema_editor, from_state, to_state
            )

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_backwards(app_label, schema_editor, from_state, to_state)
        else:
            migrations.AddIndex.database_backwards(
                self, app_label, schema_editor, from_state, to_state
            )


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("api", "0044_feedentry_feed_sort_index_with_uuid"),
    ]

    operations = [
        AddIndexConcurrentlyIfPostgreSQL(
            model_name="feedentry",
            index=models.Index(
                fields=[
                    "-published_at",
                    "-created_at",
                    "-updated_at",
                    "-uuid",
                    "feed_id",
                ],
                name="feedentry_pub_order_feed_idx",
            ),
        ),
    ]
