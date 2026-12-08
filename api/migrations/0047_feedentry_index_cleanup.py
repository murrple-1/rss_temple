# Written by hand: removes `api_feedentry` indexes that the queries do not need, as production's
# `pg_stat_user_indexes` showed, and replaces the top-image index with a smaller partial one.
#
# On PostgreSQL every index is built and dropped CONCURRENTLY, so `api_feedentry` stays readable and
# writable. That needs `atomic = False`. Other databases (SQLite in the tests) use the plain operations.
#
# Some indexes are not in Django's model state, so raw SQL drops them, on PostgreSQL only:
# - the automatic index on the `feed` foreign key (the state change is `db_index=False`, but Django's
#   own AlterField would drop the index without CONCURRENTLY),
# - the `_like` index Django makes for the `language` foreign key (a text key); nothing runs LIKE on it,
# - the GIN indexes on the full-text search columns, from 0002 and 0003. Searches always filter on the
#   user's feeds too, and Postgres uses the feed indexes for that instead. The columns stay.

from django.contrib.postgres.operations import (
    AddIndexConcurrently,
    RemoveIndexConcurrently,
)
from django.db import migrations, models


def _is_postgresql(schema_editor) -> bool:
    return schema_editor.connection.vendor == "postgresql"


class AddIndexConcurrentlyIfPostgreSQL(AddIndexConcurrently):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if _is_postgresql(schema_editor):
            super().database_forwards(app_label, schema_editor, from_state, to_state)
        else:
            migrations.AddIndex.database_forwards(
                self, app_label, schema_editor, from_state, to_state
            )

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if _is_postgresql(schema_editor):
            super().database_backwards(app_label, schema_editor, from_state, to_state)
        else:
            migrations.AddIndex.database_backwards(
                self, app_label, schema_editor, from_state, to_state
            )


class RemoveIndexConcurrentlyIfPostgreSQL(RemoveIndexConcurrently):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if _is_postgresql(schema_editor):
            super().database_forwards(app_label, schema_editor, from_state, to_state)
        else:
            migrations.RemoveIndex.database_forwards(
                self, app_label, schema_editor, from_state, to_state
            )

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if _is_postgresql(schema_editor):
            super().database_backwards(app_label, schema_editor, from_state, to_state)
        else:
            migrations.RemoveIndex.database_backwards(
                self, app_label, schema_editor, from_state, to_state
            )


def _drop_index_postgresql(name: str, create_sql: str) -> migrations.RunPython:
    """Drop index `name` CONCURRENTLY on PostgreSQL; `create_sql` (after "CREATE INDEX CONCURRENTLY
    <name> ON ") puts it back on reverse. Other databases never had these indexes."""

    def forwards(apps, schema_editor):
        if _is_postgresql(schema_editor):
            schema_editor.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")

    def backwards(apps, schema_editor):
        if _is_postgresql(schema_editor):
            schema_editor.execute(
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {create_sql}"
            )

    return migrations.RunPython(forwards, backwards)


def _drop_feed_fk_index(apps, schema_editor):
    if _is_postgresql(schema_editor):
        schema_editor.execute(
            "DROP INDEX CONCURRENTLY IF EXISTS api_feedentry_feed_id_7587c4a5"
        )
    else:
        schema_editor.execute("DROP INDEX IF EXISTS api_feedentry_feed_id_7587c4a5")


def _create_feed_fk_index(apps, schema_editor):
    concurrently = "CONCURRENTLY " if _is_postgresql(schema_editor) else ""
    schema_editor.execute(
        f"CREATE INDEX {concurrently}IF NOT EXISTS api_feedentry_feed_id_7587c4a5 "
        "ON api_feedentry (feed_id)"
    )


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("api", "0046_remove_feedentry_api_feedent_publish_bdf95e_idx"),
    ]

    operations = [
        # Build the replacement first, so the top-image job always has an index.
        AddIndexConcurrentlyIfPostgreSQL(
            model_name="feedentry",
            index=models.Index(
                condition=models.Q(has_top_image_been_processed=False),
                fields=["-published_at"],
                name="feedentry_top_image_todo_idx",
            ),
        ),
        RemoveIndexConcurrentlyIfPostgreSQL(
            model_name="feedentry",
            name="api_feedent_has_top_022e54_idx",
        ),
        RemoveIndexConcurrentlyIfPostgreSQL(
            model_name="feedentry",
            name="api_feedent_created_6bb194_idx",
        ),
        RemoveIndexConcurrentlyIfPostgreSQL(
            model_name="feedentry",
            name="api_feedent_updated_a08585_idx",
        ),
        RemoveIndexConcurrentlyIfPostgreSQL(
            model_name="feedentry",
            name="api_feedent_is_arch_6c1cc5_idx",
        ),
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterField(
                    model_name="feedentry",
                    name="feed",
                    field=models.ForeignKey(
                        db_index=False,
                        on_delete=models.deletion.CASCADE,
                        related_name="feed_entries",
                        to="api.feed",
                    ),
                ),
            ],
            database_operations=[
                migrations.RunPython(_drop_feed_fk_index, _create_feed_fk_index),
            ],
        ),
        _drop_index_postgresql(
            "api_feedentry_language_id_ba0a2c96_like",
            "api_feedentry (language_id varchar_pattern_ops)",
        ),
        _drop_index_postgresql(
            "api_feedentry_content_search_vector_idx",
            "api_feedentry USING GIN (content_search_vector)",
        ),
        _drop_index_postgresql(
            "api_feedentry_title_search_vector_idx",
            "api_feedentry USING GIN (title_search_vector)",
        ),
    ]
