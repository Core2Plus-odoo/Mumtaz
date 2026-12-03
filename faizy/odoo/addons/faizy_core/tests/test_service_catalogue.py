from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "faizy")
class TestServiceCatalogue(TransactionCase):
    """Karachi Favourites (3 Dec 2026): its own category with five services,
    flowers under Occasions, and no service charge set on any of them."""

    def test_karachi_favourites(self):
        category = self.env.ref("faizy_core.cat_favourites")
        self.assertEqual(category.code, "favourites")
        self.assertEqual(
            sorted(category.service_ids.mapped("code")),
            ["food_bakery", "food_famous", "food_nimco", "food_sweets", "shopping"],
        )
        flowers = self.env.ref("faizy_core.service_flowers")
        self.assertEqual(flowers.category_id, self.env.ref("faizy_core.cat_occasions"))
        for service in category.service_ids | flowers:
            self.assertTrue(service.active)
            self.assertFalse(service.price_pkr, service.code)
