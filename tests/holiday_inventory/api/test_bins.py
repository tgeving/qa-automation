from requests import codes
from tests.holiday_inventory.api.lib.bins import Bins

class TestBins:

    def test_bins_get_all(self):
        """Test fetching all bins."""
        bins = Bins()
        req = bins.get_all_bins()
        assert bins.status_code == codes.OK
        assert isinstance(req, list)
        assert len(req) > 0

    def test_bins_get_all_search(self):
        """Validate that when searching by a bin number the correct one is returned."""
        bins = Bins()

        bin_nu = 13
        req = bins.get_all_bins(search=bin_nu)
        assert bins.status_code == codes.OK
        assert len(req) == 1
        bin_info = req[0]
        assert bin_info["bin_no"] == bin_nu

    def test_bins_get_all_sort_by_created_at(self):
        """Sort by DESC and then ASC and validate that the bins are sorted properly."""
        bins = Bins()
        created_at = "created_at"

        asc_ord = bins.get_all_bins(sort_by=created_at, limit=10)
        assert bins.status_code == codes.OK
        assert len(asc_ord) >= 2
        values_asc = [b[created_at] for b in asc_ord]

        desc_ord = bins.get_all_bins(sort_by=created_at, order="desc", limit=10)
        assert bins.status_code == codes.OK
        assert len(desc_ord) >= 2
        values_desc = [b[created_at] for b in desc_ord]

        expected_asc = sorted(values_asc, key=lambda x: (x is None, x))
        assert values_asc == expected_asc, f"Ascending sort failed for column: {created_at}"

        expected_desc = sorted(values_desc, key=lambda x: (x is None, x), reverse=True)
        assert values_desc == expected_desc, f"Descending sort failed for column: {created_at}"

    def test_bins_get_all_collection_reverse_sort_on_term(self):
        """Verify that sorting ASC and then DESC returns inverse/mirrored results."""
        bins = Bins()

        bin_asc = bins.get_all_bins(sort_by="bin_no", order="asc")
        assert bins.status_code == codes.OK

        bin_desc = bins.get_all_bins(sort_by="bin_no", order="desc")
        assert bins.status_code == codes.OK

        if len(bin_asc) > 1:
            assert bin_asc[0]["bin_no"] != bin_desc[0]["bin_no"], (
                "ASC and DESC datasets have the same first item, sorting failed to change order."
            )

            asc_nos = [i["bin_no"] for i in bin_asc]
            desc_nos = [i["bin_no"] for i in bin_desc]

            assert desc_nos == list(reversed(asc_nos)), (
                "Descending list is not the exact reverse of the Ascending list."
            )

    def test_bins_get_all_pagination(self):
        """Validate that when setting an offset and a limit records load properly on the correct page."""
        bins = Bins()

        page1 = bins.get_all_bins(limit=2, offset=0)
        assert bins.status_code == codes.OK
        assert len(page1) == 2
        page_1_ids = {b["id"] for b in page1}

        page2 = bins.get_all_bins(limit=2, offset=2)
        assert bins.status_code == codes.OK
        assert len(page2) == 2
        page_2_ids = {b["id"] for b in page2}

        intersection = page_1_ids.intersection(page_2_ids)
        assert len(intersection) == 0, f"Offset failed! Overlapping IDs found: {intersection}"

        large_page = bins.get_all_bins(limit=3, offset=0)
        if len(large_page) >= 3:
            assert page2[0]["bin_no"] == large_page[2]["bin_no"], (
                "Offset mismatch: First item of page 2 does not match the 3rd item of non-offset dataset."
            )

    def test_bins_offset_out_of_bounds(self):
        """Verify that a high offset beyond total record count safely returns an empty list."""
        bins = Bins()
        empty_page = bins.get_all_bins(limit=10, offset=999999)

        assert bins.status_code == codes.OK
        assert isinstance(empty_page, list), "Expected a list return type."
        assert len(empty_page) == 0, "Expected an empty list when offset exceeds total records."

    def test_bins_get_by_id(self):
        """Validate that a bin can be fetched by its ID and that the returned data matches expectations."""
        bins = Bins()

        all_bins = bins.get_all_bins(limit=1)
        assert bins.status_code == codes.OK
        assert len(all_bins) > 0, "No bins found to test fetching by ID."

        first_bin = all_bins[0]
        bin_id = first_bin["id"]

        fetched_bin = bins.get_bin_by_id(bin_id=bin_id)
        assert bins.status_code == codes.OK
        assert fetched_bin["id"] == bin_id, (
            f"Fetched bin ID {fetched_bin['id']} does not match expected ID {bin_id}."
        )

    def test_bins_get_by_id_invalid(self):
        """Validate that fetching a bin by an invalid ID returns 404 NOT_FOUND."""
        bins = Bins()

        invalid_id = 999999
        bins.get_bin_by_id(bin_id=invalid_id)
        assert bins.status_code == codes.NOT_FOUND, (
            f"Expected NOT_FOUND for invalid ID, got {bins.status_code}."
        )

    def test_bins_create_and_delete(self):
        """Validate that a bin can be created and then deleted successfully."""
        bins = Bins()

        new_bin_no = 99901
        create_response = bins.create_bin(bin_no=new_bin_no)
        assert bins.status_code == codes.CREATED, f"Expected CREATED status, got {bins.status_code}."
        assert create_response["bin_no"] == new_bin_no, "Created bin number does not match expected."

        created_bin_id = create_response["id"]

        bins.delete_bin(bin_id=created_bin_id)
        assert bins.status_code == codes.OK, f"Expected OK status on deletion, got {bins.status_code}."

    def test_bins_update(self):
        """Validate that a bin's number can be updated successfully."""
        bins = Bins()

        original_bin_no = 99902
        create_response = bins.create_bin(bin_no=original_bin_no)
        assert bins.status_code == codes.CREATED, f"Expected CREATED status, got {bins.status_code}."
        created_bin_id = create_response["id"]

        updated_bin_no = 99903
        update_response = bins.update_bin(bin_id=created_bin_id, bin_no=updated_bin_no)
        assert bins.status_code == codes.OK, f"Expected OK status on update, got {bins.status_code}."
        assert update_response["bin_no"] == updated_bin_no, "Updated bin number does not match expected."

        bins.delete_bin(bin_id=created_bin_id)
        assert bins.status_code == codes.OK, f"Expected OK status on deletion, got {bins.status_code}."

    def test_bins_update_invalid_id(self):
        """Validate that updating a bin with an invalid ID returns 404 NOT_FOUND."""
        bins = Bins()

        invalid_id = 999999
        bins.update_bin(bin_id=invalid_id, bin_no=99904)
        assert bins.status_code == codes.NOT_FOUND, (
            f"Expected NOT_FOUND for invalid ID update, got {bins.status_code}."
        )

    def test_bins_delete_invalid_id(self):
        """Validate that deleting a bin with an invalid ID returns 404 NOT_FOUND."""
        bins = Bins()

        invalid_id = 999999
        bins.delete_bin(bin_id=invalid_id)
        assert bins.status_code == codes.NOT_FOUND, (
            f"Expected NOT_FOUND for invalid ID deletion, got {bins.status_code}."
        )

    def test_bins_create_duplicate(self):
        """Validate that creating a bin with a duplicate bin_no returns 409 CONFLICT."""
        bins = Bins()

        bin_no = 99907
        create_response = bins.create_bin(bin_no=bin_no)
        assert bins.status_code == codes.CREATED, f"Expected CREATED status, got {bins.status_code}."
        created_bin_id = create_response["id"]

        try:
            bins.create_bin(bin_no=bin_no)
            assert bins.status_code == codes.CONFLICT, (
                f"Expected CONFLICT for duplicate creation, got {bins.status_code}."
            )
        finally:
            bins.delete_bin(bin_id=created_bin_id)

    def test_bins_create_invalid_bin_no(self):
        """Validate that creating a bin with a non-integer/empty bin_no returns 422."""
        bins = Bins()

        bins.create_bin(bin_no="")  # type: ignore[arg-type]
        assert bins.status_code == codes.UNPROCESSABLE_ENTITY, (
            f"Expected UNPROCESSABLE_ENTITY for invalid bin_no, got {bins.status_code}."
        )

    def test_bins_update_invalid_bin_no(self):
        """Validate that updating a bin with a non-integer/empty bin_no returns 422."""
        bins = Bins()

        original_bin_no = 99906
        create_response = bins.create_bin(bin_no=original_bin_no)
        assert bins.status_code == codes.CREATED, f"Expected CREATED status, got {bins.status_code}."
        created_bin_id = create_response["id"]

        try:
            bins.update_bin(bin_id=created_bin_id, bin_no="")  # type: ignore[arg-type]
            assert bins.status_code == codes.UNPROCESSABLE_ENTITY, (
                f"Expected UNPROCESSABLE_ENTITY for invalid bin_no update, got {bins.status_code}."
            )
        finally:
            bins.delete_bin(bin_id=created_bin_id)

    def test_bins_delete_already_deleted(self):
        """Validate that deleting a bin that has already been deleted returns 404 NOT_FOUND."""
        bins = Bins()

        bin_no = 99907
        create_response = bins.create_bin(bin_no=bin_no)
        assert bins.status_code == codes.CREATED, f"Expected CREATED status, got {bins.status_code}."
        created_bin_id = create_response["id"]

        bins.delete_bin(bin_id=created_bin_id)
        assert bins.status_code == codes.OK, f"Expected OK status on first deletion, got {bins.status_code}."

        bins.delete_bin(bin_id=created_bin_id)
        assert bins.status_code == codes.NOT_FOUND, (
            f"Expected NOT_FOUND for second deletion attempt, got {bins.status_code}."
        )

    def test_bins_get_all_limit_zero(self):
        """Validate that setting limit=0 returns all records without pagination."""
        bins = Bins()

        all_bins = bins.get_all_bins(limit=0)
        assert bins.status_code == codes.OK, f"Expected OK status, got {bins.status_code}."
        assert isinstance(all_bins, list), "Expected a list of bins."
        assert len(all_bins) > 0, "Expected to retrieve at least one bin when limit=0."

    def test_bins_get_all_offset_zero(self):
        """Validate that setting offset=0 returns the first page of records."""
        bins = Bins()

        first_page_bins = bins.get_all_bins(limit=5, offset=0)
        assert bins.status_code == codes.OK, f"Expected OK status, got {bins.status_code}."
        assert isinstance(first_page_bins, list), "Expected a list of bins."
        assert len(first_page_bins) <= 5, "Expected to retrieve at most 5 bins for the first page."

    def test_bins_get_all_limit_and_offset_combination(self):
        """Validate that combining limit and offset returns the correct subset of records."""
        bins = Bins()

        first_page = bins.get_all_bins(limit=3, offset=0)
        assert bins.status_code == codes.OK, f"Expected OK status, got {bins.status_code}."
        assert len(first_page) == 3, "Expected to retrieve exactly 3 bins for the first page."

        second_page = bins.get_all_bins(limit=3, offset=3)
        assert bins.status_code == codes.OK, f"Expected OK status, got {bins.status_code}."
        assert len(second_page) == 3, "Expected to retrieve exactly 3 bins for the second page."

        first_page_ids = {b["id"] for b in first_page}
        second_page_ids = {b["id"] for b in second_page}
        intersection = first_page_ids.intersection(second_page_ids)
        assert len(intersection) == 0, f"Expected no overlap between pages, found: {intersection}"

    def test_bins_get_all_sort_by_bin_no(self):
        """Sort by bin_no ASC and then DESC and validate the bins are sorted properly."""
        bins = Bins()
        sort_column = "bin_no"

        asc_ord = bins.get_all_bins(sort_by=sort_column, limit=10)
        assert bins.status_code == codes.OK
        assert len(asc_ord) >= 2
        values_asc = [b[sort_column] for b in asc_ord]

        desc_ord = bins.get_all_bins(sort_by=sort_column, order="desc", limit=10)
        assert bins.status_code == codes.OK
        assert len(desc_ord) >= 2
        values_desc = [b[sort_column] for b in desc_ord]

        expected_asc = sorted(values_asc, key=lambda x: (x is None, x))
        assert values_asc == expected_asc, f"Ascending sort failed for column: {sort_column}"

        expected_desc = sorted(values_desc, key=lambda x: (x is None, x), reverse=True)
        assert values_desc == expected_desc, f"Descending sort failed for column: {sort_column}"

    def test_bins_get_all_sort_by_invalid_column(self):
        """Validate that sorting by an invalid column returns 422 UNPROCESSABLE_ENTITY."""
        bins = Bins()
        bins.get_all_bins(sort_by="invalid_column", limit=10)
        assert bins.status_code == codes.UNPROCESSABLE_ENTITY, (
            f"Expected UNPROCESSABLE_ENTITY for invalid sort_by, got {bins.status_code}."
        )

    def test_bins_get_all_sort_by_invalid_order(self):
        """Validate that sorting by an invalid order returns 422 UNPROCESSABLE_ENTITY."""
        bins = Bins()
        bins.get_all_bins(sort_by="bin_no", order="invalid_order", limit=10)
        assert bins.status_code == codes.UNPROCESSABLE_ENTITY, (
            f"Expected UNPROCESSABLE_ENTITY for invalid order, got {bins.status_code}."
        )

    def test_bins_get_all_with_search_and_sorting(self):
        """Validate that searching and sorting together returns the correct results."""
        bins = Bins()
        search_term = 15

        response = bins.get_all_bins(search=search_term, sort_by="bin_no", order="asc", limit=10)
        assert bins.status_code == codes.OK
        assert len(response) >= 1, "Expected at least one result for the search term."

        for b in response:
            assert b["bin_no"] == search_term, f"Expected bin_no {search_term}, got {b['bin_no']}."

    def test_bins_get_all_with_search_and_pagination(self):
        """Validate that searching and pagination together returns the correct subset of results."""
        bins = Bins()
        search_term = 18

        first_page = bins.get_all_bins(search=search_term, limit=1, offset=0)
        assert bins.status_code == codes.OK
        assert len(first_page) == 1, "Expected to retrieve 1 bin for the first page."

        second_page = bins.get_all_bins(search=search_term, limit=1, offset=1)
        assert bins.status_code == codes.OK
        assert len(second_page) <= 1, "Expected at most 1 bin for the second page."

        first_page_ids = {b["id"] for b in first_page}
        second_page_ids = {b["id"] for b in second_page}
        assert len(first_page_ids.intersection(second_page_ids)) == 0

    def test_bins_get_all_with_search_sorting_and_pagination(self):
        """Validate that searching, sorting, and pagination together returns the correct subset."""
        bins = Bins()
        search_term = 20

        first_page = bins.get_all_bins(search=search_term, sort_by="bin_no", order="asc", limit=1, offset=0)
        assert bins.status_code == codes.OK
        assert len(first_page) == 1

        second_page = bins.get_all_bins(search=search_term, sort_by="bin_no", order="asc", limit=1, offset=1)
        assert bins.status_code == codes.OK
        assert len(second_page) <= 1

        first_page_ids = {b["id"] for b in first_page}
        second_page_ids = {b["id"] for b in second_page}
        assert len(first_page_ids.intersection(second_page_ids)) == 0

    def test_bins_get_all_with_invalid_search(self):
        """Validate that searching with a non-existent bin number returns an empty list."""
        bins = Bins()
        response = bins.get_all_bins(search=999999)
        assert bins.status_code == codes.OK
        assert response == []

    def test_bins_get_all_with_invalid_limit_and_offset(self):
        """Validate that negative limit and offset values return 422 UNPROCESSABLE_ENTITY."""
        bins = Bins()
        bins.get_all_bins(limit=-5, offset=-10)
        assert bins.status_code == codes.UNPROCESSABLE_ENTITY, (
            f"Expected UNPROCESSABLE_ENTITY for invalid limit/offset, got {bins.status_code}."
        )

    def test_bins_get_all_with_max_limit(self):
        """Validate that providing the max allowed limit (100) returns available records without error."""
        bins = Bins()
        response = bins.get_all_bins(limit=100)
        assert bins.status_code == codes.OK
        assert isinstance(response, list)
        assert len(response) > 0

    def test_bins_get_all_with_large_offset(self):
        """Validate that providing a very large offset returns an empty list without error."""
        bins = Bins()
        response = bins.get_all_bins(offset=10000)
        assert bins.status_code == codes.OK
        assert response == []

    def test_bins_get_all_with_combined_invalid_params(self):
        """Validate that combined invalid search, limit, and offset returns 422."""
        bins = Bins()
        bins.get_all_bins(search=999999, limit=-5, offset=-10)
        assert bins.status_code == codes.UNPROCESSABLE_ENTITY, (
            f"Expected UNPROCESSABLE_ENTITY, got {bins.status_code}."
        )

    def test_bins_get_all_with_combined_valid_and_invalid_params(self):
        """Validate that a valid search with invalid limit/offset returns 422."""
        bins = Bins()
        bins.get_all_bins(search=22, limit=-5, offset=-10)
        assert bins.status_code == codes.UNPROCESSABLE_ENTITY, (
            f"Expected UNPROCESSABLE_ENTITY, got {bins.status_code}."
        )

    def test_bins_get_all_with_combined_valid_params(self):
        """Validate that valid search, limit, and offset return the expected subset."""
        bins = Bins()
        valid_search_term = 23
        valid_limit = 2

        response = bins.get_all_bins(search=valid_search_term, limit=valid_limit, offset=0)
        assert bins.status_code == codes.OK
        assert isinstance(response, list)
        assert len(response) <= valid_limit

        for b in response:
            assert b["bin_no"] == valid_search_term

    def test_bins_get_all_with_combined_sorting_and_pagination(self):
        """Validate that sorting and pagination together return non-overlapping pages."""
        bins = Bins()
        sort_column = "bin_no"
        valid_limit = 3

        first_page = bins.get_all_bins(sort_by=sort_column, order="asc", limit=valid_limit, offset=0)
        assert bins.status_code == codes.OK
        assert len(first_page) == valid_limit

        second_page = bins.get_all_bins(sort_by=sort_column, order="asc", limit=valid_limit, offset=valid_limit)
        assert bins.status_code == codes.OK
        assert len(second_page) <= valid_limit

        first_page_ids = {b["id"] for b in first_page}
        second_page_ids = {b["id"] for b in second_page}
        assert len(first_page_ids.intersection(second_page_ids)) == 0