# Written by hand: on PostgreSQL the index is dropped CONCURRENTLY, so `api_feedentry` stays readable and
# writable while it waits for running queries. That needs `atomic = False`. Other databases (SQLite in the
# tests) use the plain operation.
#
# `feedentry_pub_order_feed_idx` (0045) starts with the same `published_at DESC` column, so every query
# that could use this index can use that one instead.

from django.contrib.postgres.operations import RemoveIndexConcurrently
from django.db import migrations


class RemoveIndexConcurrentlyIfPostgreSQL(RemoveIndexConcurrently):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_forwards(app_label, schema_editor, from_state, to_state)
        else:
            migrations.RemoveIndex.database_forwards(
                self, app_label, schema_editor, from_state, to_state
            )

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_backwards(app_label, schema_editor, from_state, to_state)
        else:
            migrations.RemoveIndex.database_backwards(
                self, app_label, schema_editor, from_state, to_state
            )


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("api", "0045_feedentry_pub_order_feed_idx"),
    ]

    operations = [
        RemoveIndexConcurrentlyIfPostgreSQL(
            model_name="feedentry",
            name="api_feedent_publish_bdf95e_idx",
        ),
    ]
