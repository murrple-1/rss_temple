from xml.etree.cElementTree import fromstring

import xmlschema
from django.test import TestCase

from api import opml


class OPMLTestCase(TestCase):
    def test_get_schema(self):
        self.assertIsNotNone(opml.schema())

    def test_schema_success(self):
        for filepath in [
            "api/tests/test_files/opml/opml-mix.xml",
            "api/tests/test_files/opml/opml-no-groups.xml",
        ]:
            with self.subTest(filepath=filepath):
                text: str
                with open("api/tests/test_files/opml/opml-mix.xml") as f:
                    text = f.read()

                element = fromstring(text)

                opml.schema().validate(element)

    def test_schema_failed(self):
        text: str
        with open("api/tests/test_files/opml/invalid_opml.xml") as f:
            text = f.read()

        element = fromstring(text)

        with self.assertRaises(xmlschema.XMLSchemaException):
            opml.schema().validate(element)

    def test_get_grouped_entries(self):
        for filepath, group_count in [
            ("api/tests/test_files/opml/opml-mix.xml", 8),
            ("api/tests/test_files/opml/opml-no-groups.xml", 1),
        ]:
            with self.subTest(filepath=filepath):
                text: str
                with open(filepath) as f:
                    text = f.read()

                element = fromstring(text)

                grouped_entries = opml.get_grouped_entries(element)
                self.assertEqual(len(grouped_entries), group_count)

    def test_get_grouped_entries_without_titles(self):
        # `title` is optional in OPML; `text` is required. Nested folders are not supported, so they are skipped.
        element = fromstring(
            """<opml version="2.0"><head/><body>
                <outline text="Top Feed" type="rss" xmlUrl="http://example.com/top.xml"/>
                <outline text="Blank Title" title=" " type="rss" xmlUrl="http://example.com/blank.xml"/>
                <outline text="Folder">
                    <outline text="Inner Feed" type="rss" xmlUrl="http://example.com/inner.xml"/>
                    <outline text="Nested Folder">
                        <outline text="Deep Feed" type="rss" xmlUrl="http://example.com/deep.xml"/>
                    </outline>
                </outline>
            </body></opml>"""
        )

        grouped_entries = opml.get_grouped_entries(element)

        self.assertEqual(
            grouped_entries,
            {
                None: {
                    opml.Entry("Top Feed", "http://example.com/top.xml"),
                    opml.Entry("Blank Title", "http://example.com/blank.xml"),
                },
                "Folder": {
                    opml.Entry("Inner Feed", "http://example.com/inner.xml"),
                },
            },
        )

    def test_get_grouped_entries_without_any_name(self):
        element = fromstring(
            """<opml version="2.0"><head/><body>
                <outline text="" type="rss" xmlUrl="http://example.com/a.xml"/>
            </body></opml>"""
        )

        grouped_entries = opml.get_grouped_entries(element)

        self.assertEqual(
            grouped_entries, {None: {opml.Entry(None, "http://example.com/a.xml")}}
        )
