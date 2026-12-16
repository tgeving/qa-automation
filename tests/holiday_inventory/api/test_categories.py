from requests import codes
from tests.holiday_inventory.api.lib.category import Categories


class TestCategories:

    def test_categories_get_all_categories(self):
        """Test fetching all categories."""
        categories = Categories()
        req = categories.get_all_categories()
        assert categories.status_code == codes.OK
        assert isinstance(req, list)
        assert len(req) > 0

    def test_categories_get_all_categories_search(self):
        """Validate that when searching by category name the correct one is returned."""
        categories = Categories()

        category_name = "House"
        req = categories.get_all_categories(search=category_name)
        assert categories.status_code == codes.OK
        assert len(req) == 1
        cat_info = req[0]
        assert cat_info["category_name"] == category_name

    def test_categories_get_all_categories_sort_by_created_at(self):
        """Sort by DESC and then ASC and validate that the categories are sorted properly."""
        categories = Categories()
        created_at = "created_at"

        asc_ord = categories.get_all_categories(sort_by=created_at, limit=10)
        assert categories.status_code == codes.OK
        assert len(asc_ord) >= 2
        values_asc = [item[created_at] for item in asc_ord]

        desc_ord = categories.get_all_categories(sort_by=created_at, order="desc", limit=10)
        assert categories.status_code == codes.OK
        assert len(desc_ord) >= 2
        values_desc = [item[created_at] for item in desc_ord]

        expected_asc = sorted(values_asc, key=lambda x: (x is None, x))
        assert values_asc == expected_asc, f"Ascending sort failed for column: {created_at}"

        expected_desc = sorted(values_desc, key=lambda x: (x is None, x), reverse=True)
        assert values_desc == expected_desc, f"Descending sort failed for column: {created_at}"

    def test_categories_get_all_categories_reverse_sort_on_term(self):
        """Verify that sorting ASC and then DESC returns inverse/mirrored results."""
        categories = Categories()

        categories_asc = categories.get_all_categories(sort_by="category_name", order="asc")
        assert categories.status_code == codes.OK

        categories_desc = categories.get_all_categories(sort_by="category_name", order="desc")
        assert categories.status_code == codes.OK

        if len(categories_asc) > 1:
            assert categories_asc[0]["id"] != categories_desc[0]["id"], (
                "ASC and DESC datasets are identical, sorting failed to change order."
            )

            asc_names = [i["category_name"] for i in categories_asc]
            desc_names = [i["category_name"] for i in categories_desc]

            assert desc_names == list(reversed(asc_names)), (
                "Descending list is not the exact reverse of the Ascending list."
            )

    def test_categories_get_all_categories_pagination(self):
        """Validate that when setting an offset and a limit records load properly on the correct page."""
        categories = Categories()

        page1 = categories.get_all_categories(limit=2, offset=0)
        assert categories.status_code == codes.OK
        assert len(page1) == 2
        page_1_ids = {category["id"] for category in page1}

        page2 = categories.get_all_categories(limit=2, offset=2)
        assert categories.status_code == codes.OK
        assert len(page2) == 2
        page_2_ids = {category["id"] for category in page2}

        intersection = page_1_ids.intersection(page_2_ids)
        assert len(intersection) == 0, f"Offset failed! Overlapping IDs found: {intersection}"

        large_page = categories.get_all_categories(limit=3, offset=0)
        if len(large_page) >= 3:
            assert page2[0]["id"] == large_page[2]["id"], (
                "Offset mismatch: Category at offset 2 does not match the 3rd category of non-offset dataset."
            )

    def test_offset_out_of_bounds(self):
        """Verify that a high offset beyond total record count safely returns an empty list."""
        categories = Categories()
        empty_page = categories.get_all_categories(limit=10, offset=999999)

        assert categories.status_code == codes.OK
        assert isinstance(empty_page, list)
        assert len(empty_page) == 0

    def test_categories_get_by_id(self):
        """Validate that a category can be fetched by its ID."""
        categories = Categories()
        all_categories = categories.get_all_categories(limit=1)
        assert categories.status_code == codes.OK
        assert len(all_categories) > 0

        category_id = all_categories[0]["id"]
        fetched = categories.get_category_by_id(category_id=category_id)
        assert categories.status_code == codes.OK
        assert fetched["id"] == category_id

    def test_categories_get_by_id_invalid(self):
        """Validate that fetching a category by an invalid ID returns 404 NOT_FOUND."""
        categories = Categories()
        categories.get_category_by_id(category_id=999999)
        assert categories.status_code == codes.NOT_FOUND

    def test_categories_create_and_delete(self):
        """Validate that a category can be created and then deleted successfully."""
        categories = Categories()

        new_name = "Test Category Automation"
        created = categories.create_category(category_name=new_name)
        assert categories.status_code == codes.CREATED
        assert created["category_name"] == new_name

        categories.delete_category(category_id=created["id"])
        assert categories.status_code == codes.OK

    def test_categories_update(self):
        """Validate that a category's name can be updated successfully."""
        categories = Categories()

        created = categories.create_category(category_name="Original Category")
        assert categories.status_code == codes.CREATED
        category_id = created["id"]

        try:
            updated = categories.update_category(
                category_id=category_id, category_name="Updated Category"
            )
            assert categories.status_code == codes.OK
            assert updated["category_name"] == "Updated Category"
        finally:
            categories.delete_category(category_id=category_id)

    def test_categories_update_invalid_id(self):
        """Validate that updating a category with an invalid ID returns 404 NOT_FOUND."""
        categories = Categories()
        categories.update_category(category_id=999999, category_name="Nonexistent")
        assert categories.status_code == codes.NOT_FOUND

    def test_categories_delete_invalid_id(self):
        """Validate that deleting a category with an invalid ID returns 404 NOT_FOUND."""
        categories = Categories()
        categories.delete_category(category_id=999999)
        assert categories.status_code == codes.NOT_FOUND

    def test_categories_create_duplicate(self):
        """Validate that creating a duplicate category returns 409 CONFLICT."""
        categories = Categories()

        name = "Duplicate Category Test"
        created = categories.create_category(category_name=name)
        assert categories.status_code == codes.CREATED
        category_id = created["id"]

        try:
            categories.create_category(category_name=name)
            assert categories.status_code == codes.CONFLICT
        finally:
            categories.delete_category(category_id=category_id)

    def test_categories_create_empty_name(self):
        """Validate that creating a category with an empty name returns 422 UNPROCESSABLE_ENTITY."""
        categories = Categories()
        categories.create_category(category_name="")
        assert categories.status_code == codes.UNPROCESSABLE_ENTITY

    def test_categories_update_empty_name(self):
        """Validate that updating a category with an empty name returns 422 UNPROCESSABLE_ENTITY."""
        categories = Categories()

        created = categories.create_category(category_name="Category To Empty")
        assert categories.status_code == codes.CREATED
        category_id = created["id"]

        try:
            categories.update_category(category_id=category_id, category_name="")
            assert categories.status_code == codes.UNPROCESSABLE_ENTITY
        finally:
            categories.delete_category(category_id=category_id)

    def test_categories_delete_already_deleted(self):
        """Validate that deleting an already-deleted category returns 404 NOT_FOUND."""
        categories = Categories()

        created = categories.create_category(category_name="Category Delete Twice")
        assert categories.status_code == codes.CREATED
        category_id = created["id"]

        categories.delete_category(category_id=category_id)
        assert categories.status_code == codes.OK

        categories.delete_category(category_id=category_id)
        assert categories.status_code == codes.NOT_FOUND

    def test_categories_get_all_invalid_limit_and_offset(self):
        """Validate that negative limit and offset return 422 UNPROCESSABLE_ENTITY."""
        categories = Categories()
        categories.get_all_categories(limit=-5, offset=-10)
        assert categories.status_code == codes.UNPROCESSABLE_ENTITY
    