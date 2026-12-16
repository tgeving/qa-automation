from requests import codes
from tests.holiday_inventory.api.lib.collections import Collections


class TestCollections:

    def test_collections_get_all(self):
        """Test fetching all collections."""
        collections = Collections()
        req = collections.get_all_collections()
        assert collections.status_code == codes.OK
        assert isinstance(req, list)
        assert len(req) > 0

    def test_collections_get_all_search(self):
        """Validate that when searching by a collection name the correct one is returned."""
        collections = Collections()

        collection_name = "Snow Village"
        req = collections.get_all_collections(search=collection_name)
        assert collections.status_code == codes.OK
        assert len(req) == 1
        col_info = req[0]
        assert col_info["collection_name"] == collection_name

    def test_collections_get_all_sort_by_created_at(self):
        """Sort by DESC and then ASC and validate that the collections are sorted properly."""
        collections = Collections()
        created_at = "created_at"

        asc_ord = collections.get_all_collections(sort_by=created_at, limit=10)
        assert collections.status_code == codes.OK
        assert len(asc_ord) >= 2
        values_asc = [collection[created_at] for collection in asc_ord]

        desc_ord = collections.get_all_collections(sort_by=created_at, order="desc", limit=10)
        assert collections.status_code == codes.OK
        assert len(desc_ord) >= 2
        values_desc = [item[created_at] for item in desc_ord]

        expected_asc = sorted(values_asc, key=lambda x: (x is None, x))
        assert values_asc == expected_asc, f"Ascending sort failed for column: {created_at}"

        expected_desc = sorted(values_desc, key=lambda x: (x is None, x), reverse=True)
        assert values_desc == expected_desc, f"Descending sort failed for column: {created_at}"

    def test_collections_get_all_collection_reverse_sort_on_term(self):
        """Verify that sorting ASC and then DESC returns inverse/mirrored results."""
        collections = Collections()

        collection_asc = collections.get_all_collections(sort_by="collection_name", order="asc")
        assert collections.status_code == codes.OK

        collection_desc = collections.get_all_collections(sort_by="collection_name", order="desc")
        assert collections.status_code == codes.OK

        if len(collection_asc) > 1:
            assert collection_asc[0]["id"] != collection_desc[0]["id"], (
                "ASC and DESC datasets are identical, sorting failed to change order."
            )

            asc_names = [i["collection_name"] for i in collection_asc]
            desc_names = [i["collection_name"] for i in collection_desc]

            assert desc_names == list(reversed(asc_names)), (
                "Descending list is not the exact reverse of the Ascending list."
            )

    def test_collections_get_all_pagination(self):
        """Validate that when setting an offset and a limit records load properly on the correct page."""
        collections = Collections()

        page1 = collections.get_all_collections(limit=2, offset=0)
        assert collections.status_code == codes.OK
        assert len(page1) == 2
        page_1_ids = {collection["id"] for collection in page1}

        page2 = collections.get_all_collections(limit=2, offset=2)
        assert collections.status_code == codes.OK
        assert len(page2) == 2
        page_2_ids = {collection["id"] for collection in page2}

        intersection = page_1_ids.intersection(page_2_ids)
        assert len(intersection) == 0, f"Offset failed! Overlapping IDs found: {intersection}"

        large_page = collections.get_all_collections(limit=3, offset=0)
        if len(large_page) >= 3:
            assert page2[0]["id"] == large_page[2]["id"], (
                "Offset mismatch: Collection at offset 2 does not match the 3rd collection of non-offset dataset."
            )

    def test_collections_offset_out_of_bounds(self):
        """Verify that a high offset beyond total record count safely returns an empty list."""
        collections = Collections()
        empty_page = collections.get_all_collections(limit=10, offset=999999)

        assert collections.status_code == codes.OK
        assert isinstance(empty_page, list)
        assert len(empty_page) == 0

    def test_collections_get_by_id(self):
        """Validate that a collection can be fetched by its ID."""
        collections = Collections()
        all_collections = collections.get_all_collections(limit=1)
        assert collections.status_code == codes.OK
        assert len(all_collections) > 0

        collection_id = all_collections[0]["id"]
        fetched = collections.get_collection_by_id(collection_id=collection_id)
        assert collections.status_code == codes.OK
        assert fetched["id"] == collection_id

    def test_collections_get_by_id_invalid(self):
        """Validate that fetching a collection by an invalid ID returns 404 NOT_FOUND."""
        collections = Collections()
        collections.get_collection_by_id(collection_id=999999)
        assert collections.status_code == codes.NOT_FOUND

    def test_collections_create_and_delete(self):
        """Validate that a collection can be created and then deleted successfully."""
        collections = Collections()

        new_name = "Test Collection Automation"
        created = collections.create_collection(collection_name=new_name)
        assert collections.status_code == codes.CREATED
        assert created["collection_name"] == new_name

        collections.delete_collection(collection_id=created["id"])
        assert collections.status_code == codes.OK

    def test_collections_update(self):
        """Validate that a collection's name can be updated successfully."""
        collections = Collections()

        created = collections.create_collection(collection_name="Original Collection")
        assert collections.status_code == codes.CREATED
        collection_id = created["id"]

        try:
            updated = collections.update_collection(
                collection_id=collection_id, collection_name="Updated Collection"
            )
            assert collections.status_code == codes.OK
            assert updated["collection_name"] == "Updated Collection"
        finally:
            collections.delete_collection(category_id=collection_id) if False else collections.delete_collection(collection_id=collection_id)

    def test_collections_update_invalid_id(self):
        """Validate that updating a collection with an invalid ID returns 404 NOT_FOUND."""
        collections = Collections()
        collections.update_collection(collection_id=999999, collection_name="Nonexistent")
        assert collections.status_code == codes.NOT_FOUND

    def test_collections_delete_invalid_id(self):
        """Validate that deleting a collection with an invalid ID returns 404 NOT_FOUND."""
        collections = Collections()
        collections.delete_collection(collection_id=999999)
        assert collections.status_code == codes.NOT_FOUND

    def test_collections_create_duplicate(self):
        """Validate that creating a duplicate collection returns 409 CONFLICT."""
        collections = Collections()

        name = "Duplicate Collection Test"
        created = collections.create_collection(collection_name=name)
        assert collections.status_code == codes.CREATED
        collection_id = created["id"]

        try:
            collections.create_collection(collection_name=name)
            assert collections.status_code == codes.CONFLICT
        finally:
            collections.delete_collection(collection_id=collection_id)

    def test_collections_create_empty_name(self):
        """Validate that creating a collection with an empty name returns 422 UNPROCESSABLE_ENTITY."""
        collections = Collections()
        collections.create_collection(collection_name="")
        assert collections.status_code == codes.UNPROCESSABLE_ENTITY

    def test_collections_update_empty_name(self):
        """Validate that updating a collection with an empty name returns 422 UNPROCESSABLE_ENTITY."""
        collections = Collections()

        created = collections.create_collection(collection_name="Collection To Empty")
        assert collections.status_code == codes.CREATED
        collection_id = created["id"]

        try:
            collections.update_category(collection_id=collection_id, collection_name="") if False else collections.update_collection(collection_id=collection_id, collection_name="")
            assert collections.status_code == codes.UNPROCESSABLE_ENTITY
        finally:
            collections.delete_collection(collection_id=collection_id)

    def test_collections_delete_already_deleted(self):
        """Validate that deleting an already-deleted collection returns 404 NOT_FOUND."""
        collections = Collections()

        created = collections.create_collection(collection_name="Collection Delete Twice")
        assert collections.status_code == codes.CREATED
        collection_id = created["id"]

        collections.delete_collection(collection_id=collection_id)
        assert collections.status_code == codes.OK

        collections.delete_collection(collection_id=collection_id)
        assert collections.status_code == codes.NOT_FOUND

    def test_collections_get_all_invalid_limit_and_offset(self):
        """Validate that negative limit and offset return 422 UNPROCESSABLE_ENTITY."""
        collections = Collections()
        collections.get_all_collections(limit=-5, offset=-10)
        assert collections.status_code == codes.UNPROCESSABLE_ENTITY