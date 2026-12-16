from requests import codes
from tests.holiday_inventory.api.lib.locations import Locations


class TestLocations:

    def test_locations_get_all(self):
        """Test fetching all locations."""
        locations = Locations()
        req = locations.get_all_locations()
        assert locations.status_code == codes.OK
        assert isinstance(req, list)
        assert len(req) > 0

    def test_locations_get_all_search(self):
        """Validate that when searching by a location name the correct one is returned."""
        locations = Locations()

        location_name = "Office"
        req = locations.get_all_locations(search=location_name)
        assert locations.status_code == codes.OK
        assert len(req) == 1
        loc_info = req[0]
        assert loc_info["location_name"] == location_name

    def test_locations_get_all_sort_by_created_at(self):
        """Sort by DESC and then ASC and validate that the locations are sorted properly."""
        locations = Locations()
        created_at = "created_at"

        asc_ord = locations.get_all_locations(sort_by=created_at, limit=10)
        assert locations.status_code == codes.OK
        assert len(asc_ord) >= 2
        values_asc = [location[created_at] for location in asc_ord]

        desc_ord = locations.get_all_locations(sort_by=created_at, order="desc", limit=10)
        assert locations.status_code == codes.OK
        assert len(desc_ord) >= 2
        values_desc = [location[created_at] for location in desc_ord]

        expected_asc = sorted(values_asc, key=lambda x: (x is None, x))
        assert values_asc == expected_asc, f"Ascending sort failed for column: {created_at}"

        expected_desc = sorted(values_desc, key=lambda x: (x is None, x), reverse=True)
        assert values_desc == expected_desc, f"Descending sort failed for column: {created_at}"

    def test_locations_get_all_locations_reverse_sort_on_term(self):
        """Verify that sorting ASC and then DESC returns inverse/mirrored results."""
        locations = Locations()

        location_asc = locations.get_all_locations(sort_by="location_name", order="asc")
        assert locations.status_code == codes.OK

        location_desc = locations.get_all_locations(sort_by="location_name", order="desc")
        assert locations.status_code == codes.OK

        if len(location_asc) > 1:
            assert location_asc[0]["id"] != location_desc[0]["id"], (
                "ASC and DESC datasets are identical, sorting failed to change order."
            )

            asc_names = [i["location_name"] for i in location_asc]
            desc_names = [i["location_name"] for i in location_desc]

            assert desc_names == list(reversed(asc_names)), (
                "Descending list is not the exact reverse of the Ascending list."
            )

    def test_locations_get_all_pagination(self):
        """Validate that when setting an offset and a limit records load properly on the correct page."""
        locations = Locations()

        page1 = locations.get_all_locations(limit=2, offset=0)
        assert locations.status_code == codes.OK
        assert len(page1) == 2
        page_1_ids = {loc["id"] for loc in page1}

        page2 = locations.get_all_locations(limit=2, offset=2)
        assert locations.status_code == codes.OK
        assert len(page2) == 2
        page_2_ids = {loc["id"] for loc in page2}

        intersection = page_1_ids.intersection(page_2_ids)
        assert len(intersection) == 0, f"Offset failed! Overlapping IDs found: {intersection}"

        large_page = locations.get_all_locations(limit=3, offset=0)
        if len(large_page) >= 3:
            assert page2[0]["id"] == large_page[2]["id"], (
                "Offset mismatch: Location at offset 2 does not match the 3rd location of non-offset dataset."
            )

    def test_locations_offset_out_of_bounds(self):
        """Verify that a high offset beyond total record count safely returns an empty list."""
        locations = Locations()
        empty_page = locations.get_all_locations(limit=10, offset=999999)

        assert locations.status_code == codes.OK
        assert isinstance(empty_page, list)
        assert len(empty_page) == 0

    def test_locations_get_by_id(self):
        """Validate that a location can be fetched by its ID."""
        locations = Locations()
        all_locations = locations.get_all_locations(limit=1)
        assert locations.status_code == codes.OK
        assert len(all_locations) > 0

        location_id = all_locations[0]["id"]
        fetched = locations.get_location_by_id(location_id=location_id)
        assert locations.status_code == codes.OK
        assert fetched["id"] == location_id

    def test_locations_get_by_id_invalid(self):
        """Validate that fetching a location by an invalid ID returns 404 NOT_FOUND."""
        locations = Locations()
        locations.get_location_by_id(location_id=999999)
        assert locations.status_code == codes.NOT_FOUND

    def test_locations_create_and_delete(self):
        """Validate that a location can be created and then deleted successfully."""
        locations = Locations()

        new_name = "Test Location Automation"
        created = locations.create_location(location_name=new_name)
        assert locations.status_code == codes.CREATED
        assert created["location_name"] == new_name

        locations.delete_location(location_id=created["id"])
        assert locations.status_code == codes.OK

    def test_locations_update(self):
        """Validate that a location's name can be updated successfully."""
        locations = Locations()

        created = locations.create_location(location_name="Original Location")
        assert locations.status_code == codes.CREATED
        location_id = created["id"]

        try:
            updated = locations.update_location(
                location_id=location_id, location_name="Updated Location"
            )
            assert locations.status_code == codes.OK
            assert updated["location_name"] == "Updated Location"
        finally:
            locations.delete_location(location_id=location_id)

    def test_locations_update_invalid_id(self):
        """Validate that updating a location with an invalid ID returns 404 NOT_FOUND."""
        locations = Locations()
        locations.update_location(location_id=999999, location_name="Nonexistent")
        assert locations.status_code == codes.NOT_FOUND

    def test_locations_delete_invalid_id(self):
        """Validate that deleting a location with an invalid ID returns 404 NOT_FOUND."""
        locations = Locations()
        locations.delete_location(location_id=999999)
        assert locations.status_code == codes.NOT_FOUND

    def test_locations_create_duplicate(self):
        """Validate that creating a duplicate location returns 409 CONFLICT."""
        locations = Locations()

        name = "Duplicate Location Test"
        created = locations.create_location(location_name=name)
        assert locations.status_code == codes.CREATED
        location_id = created["id"]

        try:
            locations.create_location(location_name=name)
            assert locations.status_code == codes.CONFLICT
        finally:
            locations.delete_location(location_id=location_id)

    def test_locations_create_empty_name(self):
        """Validate that creating a location with an empty name returns 422 UNPROCESSABLE_ENTITY."""
        locations = Locations()
        locations.create_location(location_name="")
        assert locations.status_code == codes.UNPROCESSABLE_ENTITY

    def test_locations_update_empty_name(self):
        """Validate that updating a location with an empty name returns 422 UNPROCESSABLE_ENTITY."""
        locations = Locations()

        created = locations.create_location(location_name="Location To Empty")
        assert locations.status_code == codes.CREATED
        location_id = created["id"]

        try:
            locations.update_location(location_id=location_id, location_name="")
            assert locations.status_code == codes.UNPROCESSABLE_ENTITY
        finally:
            locations.delete_location(location_id=location_id)

    def test_locations_delete_already_deleted(self):
        """Validate that deleting an already-deleted location returns 404 NOT_FOUND."""
        locations = Locations()

        created = locations.create_location(location_name="Location Delete Twice")
        assert locations.status_code == codes.CREATED
        location_id = created["id"]

        locations.delete_location(location_id=location_id)
        assert locations.status_code == codes.OK

        locations.delete_location(location_id=location_id)
        assert locations.status_code == codes.NOT_FOUND

    def test_locations_get_all_invalid_limit_and_offset(self):
        """Validate that negative limit and offset return 422 UNPROCESSABLE_ENTITY."""
        locations = Locations()
        locations.get_all_locations(limit=-5, offset=-10)
        assert locations.status_code == codes.UNPROCESSABLE_ENTITY