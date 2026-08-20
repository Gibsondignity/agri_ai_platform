# Refactoring Task TODO

## Phase 1: Update Dashboard Views

- [ ] 1.1 admin_pending_verifications - Add filters (search, role, verification status, location, date_joined, sort, pagination)
- [ ] 1.2 admin_manage_categories - Add filters (search by name, date range, sort, pagination)
- [ ] 1.3 admin_manage_inquiries - Add filters (search, farmer, buyer, product, status, date range, sort)

## Phase 2: Update Accounts Views

- [ ] 2.1 verification_queue - Add full filtering to pending and reviewed tables

## Phase 3: Update Templates

- [ ] 3.1 admin_pending_verifications.html - Full filter panel + modern table + empty state + pagination
- [ ] 3.2 admin_manage_products.html - Full filter panel + modern table + empty state + pagination
- [ ] 3.3 admin_manage_categories.html - Full filter panel + modern table + empty state + pagination
- [ ] 3.4 admin_manage_price_data.html - Full filter panel + modern table + empty state + pagination
- [ ] 3.5 admin_manage_inquiries.html - Full filter panel + modern table + empty state + pagination
- [ ] 3.6 admin_reports.html - Add filters + summary cards + analytics sections + export
- [ ] 3.7 verification_queue.html - Full filter panel + modern table + empty state + pagination

## Phase 4: Testing & Verification

- [ ] 4.1 Test filters work in Django views using GET parameters
- [ ] 4.2 Test pagination preserves filters
- [ ] 4.3 Test sorting preserves filters
- [ ] 4.4 Test clear filters resets all query parameters
- [ ] 4.5 Verify modern Tailwind design
- [ ] 4.6 Verify empty-state messages display correctly
