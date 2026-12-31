"""Exact design attributes, independent of a component's display name."""

# Ordered by family for BOM presentation. No fuzzy equivalence of ordering
# codes or interpretation of a project's inclusion flags as purchase counts.
SOURCING = {
    "manufacturer": "Manufacturer",
    "manufacturer_part": "Manufacturer Part",
    "supplier": "Supplier",
    "supplier_part": "Supplier Part",
    "add_into_bom": "Add into BOM",
}
TITLES = {
    "manufacturer": "制造商",
    "manufacturer_part": "厂家料号",
    "supplier": "供应商",
    "supplier_part": "供应商料号",
    "add_into_bom": "BOM 收录标记",
}
BASE_FIELDS = ("device", "value", "footprint")
FIELDS = (*BASE_FIELDS, *SOURCING)
