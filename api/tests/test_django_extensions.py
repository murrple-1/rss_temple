from django.test import TestCase

from api.django_extensions import bulk_create_iter


class DjangoExtensionsTestCase(TestCase):
    def test_bulk_create_iter(self):
        from api.models import ClassifierLabel

        bulk_create_iter(
            (ClassifierLabel(text=f"Label {i}") for i in range(100)),
            ClassifierLabel,
            batch_size=10,
        )
