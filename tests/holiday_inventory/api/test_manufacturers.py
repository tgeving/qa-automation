from requests import codes
from tests.holiday_inventory.api.lib.manufacturers import Manufacturers


class TestManufacturers:

    def test_manufacturers_get_all(self):
        """Test fetching all manufacturers."""
        manufacturers = Manufacturers()
        req = manufacturers.get_all_manufacturers()
        assert manufacturers.status_code == codes.OK
        assert isinstance(req, list)
        assert len(req) > 0

    def test_manufacturers_get_all_search(self):
        """Validate that when searching by manufacturer name the correct one is returned."""
        manufacturers = Manufacturers()

        manufacturer_name = "Department 56"
        req = manufacturers.get_all_manufacturers(search=manufacturer_name)
        assert manufacturers.status_code == codes.OK
        assert len(req) >= 1
        assert any(m["manufacturer_name"] == manufacturer_name for m in req)

    def test_manufacturers_get_all_sort_by_created_at(self):
        """Sort by DESC and then ASC and validate that the manufacturers are sorted properly."""
        manufacturers = Manufacturers()
        created_at = "created_at"

        asc_ord = manufacturers.get_all_manufacturers(sort_by=created_at, limit=10)
        assert manufacturers.status_code == codes.OK
        values_asc = [m[created_at] for m in asc_ord]

        desc_ord = manufacturers.get_all_manufacturers(
            sort_by=created_at, order="desc", limit=10
        )
        assert manufacturers.status_code == codes.OK
        values_desc = [m[created_at] for m in desc_ord]

        expected_asc = sorted(values_asc, key=lambda x: (x is None, x))
        assert values_asc == expected_asc, f"Ascending sort failed for column: {created_at}"

        expected_desc = sorted(values_desc, key=lambda x: (x is None, x), reverse=True)
        assert values_desc == expected_desc, f"Descending sort failed for column: {created_at}"

    def test_manufacturers_get_all_reverse_sort_on_name(self):
        """Verify that sorting ASC and then DESC returns inverse/mirrored results."""
        manufacturers = Manufacturers()

        mfg_asc = manufacturers.get_all_manufacturers(
            sort_by="manufacturer_name", order="asc"
        )
        assert manufacturers.status_code == codes.OK

        mfg_desc = manufacturers.get_all_manufacturers(
            sort_by="manufacturer_name", order="desc"
        )
        assert manufacturers.status_code == codes.OK

        if len(mfg_asc) > 1:
            assert mfg_asc[0]["id"] != mfg_desc[0]["id"], (
                "ASC and DESC datasets are identical, sorting failed to change order."
            )

            asc_names = [i["manufacturer_name"] for i in mfg_asc]
            desc_names = [i["manufacturer_name"] for i in mfg_desc]

            assert desc_names == list(reversed(asc_names)), (
                "Descending list is not the exact reverse of the Ascending list."
            )

    def test_manufacturers_get_all_pagination(self):
        """Validate that when setting an offset and a limit records load properly on the correct page."""
        manufacturers = Manufacturers()

        all_mfgs = manufacturers.get_all_manufacturers()
        assert manufacturers.status_code == codes.OK

        if len(all_mfgs) >= 2:
            page1 = manufacturers.get_all_manufacturers(limit=1, offset=0)
            assert manufacturers.status_code == codes.OK
            assert len(page1) == 1

            page2 = manufacturers.get_all_manufacturers(limit=1, offset=1)
            assert manufacturers.status_code == codes.OK
            assert len(page2) == 1

            assert page1[0]["id"] != page2[0]["id"]
            assert page2[0]["id"] == all_mfgs[1]["id"]

    def test_manufacturers_offset_out_of_bounds(self):
        """Verify that a high offset beyond total record count safely returns an empty list."""
        manufacturers = Manufacturers()
        empty_page = manufacturers.get_all_manufacturers(limit=10, offset=999999)

        assert manufacturers.status_code == codes.OK
        assert isinstance(empty_page, list)
        assert len(empty_page) == 0

    def test_manufacturers_get_by_id(self):
        """Validate that a manufacturer can be fetched by its ID."""
        manufacturers = Manufacturers()
        all_mfgs = manufacturers.get_all_manufacturers(limit=1)
        assert manufacturers.status_code == codes.OK
        assert len(all_mfgs) > 0

        mfg_id = all_mfgs[0]["id"]
        fetched = manufacturers.get_manufacturer_by_id(manufacturer_id=mfg_id)
        assert manufacturers.status_code == codes.OK
        assert fetched["id"] == mfg_id

    def test_manufacturers_get_by_id_invalid(self):
        """Validate that fetching a manufacturer by an invalid ID returns 404 NOT_FOUND."""
        manufacturers = Manufacturers()
        manufacturers.get_manufacturer_by_id(manufacturer_id=999999)
        assert manufacturers.status_code == codes.NOT_FOUND

    def test_manufacturers_create_and_delete(self):
        """Validate that a manufacturer can be created and then deleted successfully."""
        manufacturers = Manufacturers()

        new_name = "Test Manufacturer Automation"
        created = manufacturers.create_manufacturer(manufacturer_name=new_name)
        assert manufacturers.status_code == codes.CREATED
        assert created["manufacturer_name"] == new_name

        manufacturers.delete_manufacturer(manufacturer_id=created["id"])
        assert manufacturers.status_code == codes.OK

    def test_manufacturers_update(self):
        """Validate that a manufacturer's name can be updated successfully."""
        manufacturers = Manufacturers()

        created = manufacturers.create_manufacturer(
            manufacturer_name="Original Manufacturer"
        )
        assert manufacturers.status_code == codes.CREATED
        mfg_id = created["id"]

        try:
            updated = manufacturers.update_manufacturer(
                manufacturer_id=mfg_id, manufacturer_name="Updated Manufacturer"
            )
            assert manufacturers.status_code == codes.OK
            assert updated["manufacturer_name"] == "Updated Manufacturer"
        finally:
            manufacturers.delete_manufacturer(manufacturer_id=mfg_id)

    def test_manufacturers_update_invalid_id(self):
        """Validate that updating a manufacturer with an invalid ID returns 404 NOT_FOUND."""
        manufacturers = Manufacturers()
        manufacturers.update_manufacturer(
            manufacturer_id=999999, manufacturer_name="Nonexistent"
        )
        assert manufacturers.status_code == codes.NOT_FOUND

    def test_manufacturers_delete_invalid_id(self):
        """Validate that deleting a manufacturer with an invalid ID returns 404 NOT_FOUND."""
        manufacturers = Manufacturers()
        manufacturers.delete_manufacturer(manufacturer_id=999999)
        assert manufacturers.status_code == codes.NOT_FOUND

    def test_manufacturers_create_duplicate(self):
        """Validate that creating a duplicate manufacturer returns 409 CONFLICT."""
        manufacturers = Manufacturers()

        name = "Duplicate Manufacturer Test"
        created = manufacturers.create_manufacturer(manufacturer_name=name)
        assert manufacturers.status_code == codes.CREATED
        mfg_id = created["id"]

        try:
            manufacturers.create_manufacturer(manufacturer_name=name)
            assert manufacturers.status_code == codes.CONFLICT
        finally:
            manufacturers.delete_manufacturer(manufacturer_id=mfg_id)

    def test_manufacturers_create_empty_name(self):
        """Validate that creating a manufacturer with an empty name returns 422 UNPROCESSABLE_ENTITY."""
        manufacturers = Manufacturers()
        manufacturers.create_manufacturer(manufacturer_name="")
        assert manufacturers.status_code == codes.UNPROCESSABLE_ENTITY

    def test_manufacturers_update_empty_name(self):
        """Validate that updating a manufacturer with an empty name returns 422 UNPROCESSABLE_ENTITY."""
        manufacturers = Manufacturers()

        created = manufacturers.create_manufacturer(
            manufacturer_name="Manufacturer To Empty"
        )
        assert manufacturers.status_code == codes.CREATED
        mfg_id = created["id"]

        try:
            manufacturers.update_manufacturer(
                manufacturer_id=mfg_id, manufacturer_name=""
            )
            assert manufacturers.status_code == codes.UNPROCESSABLE_ENTITY
        finally:
            manufacturers.delete_manufacturer(manufacturer_id=mfg_id)

    def test_manufacturers_delete_already_deleted(self):
        """Validate that deleting an already-deleted manufacturer returns 404 NOT_FOUND."""
        manufacturers = Manufacturers()

        created = manufacturers.create_manufacturer(
            manufacturer_name="Manufacturer Delete Twice"
        )
        assert manufacturers.status_code == codes.CREATED
        mfg_id = created["id"]

        manufacturers.delete_manufacturer(manufacturer_id=mfg_id)
        assert manufacturers.status_code == codes.OK

        manufacturers.delete_manufacturer(manufacturer_id=mfg_id)
        assert manufacturers.status_code == codes.NOT_FOUND

    def test_manufacturers_get_all_invalid_limit_and_offset(self):
        """Validate that negative limit and offset return 422 UNPROCESSABLE_ENTITY."""
        manufacturers = Manufacturers()
        manufacturers.get_all_manufacturers(limit=-5, offset=-10)
        assert manufacturers.status_code == codes.UNPROCESSABLE_ENTITY