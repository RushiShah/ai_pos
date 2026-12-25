"""Starting points for a country's sales tax. A business checks them with its own adviser before relying on them."""

WARNING = ("Rates and wording change, and special cases are not covered. Have a local tax specialist check them "
           "before you rely on them.")


def _split(name: str, *parts: tuple[str, str]) -> tuple[str, list[dict]]:
    return name, [{"name": part, "rate": rate, "compound": False} for part, rate in parts]


# code: (country, tax number label, invoice title, prices include tax, categories)
PACKS = {
    "IN": ("India", "GSTIN", "Tax Invoice", True,
           [_split("GST 18%", ("CGST", "9"), ("SGST", "9")), _split("GST 5%", ("CGST", "2.5"), ("SGST", "2.5")),
            _split("GST 40%", ("CGST", "20"), ("SGST", "20")), _split("IGST 18% (other state)", ("IGST", "18")),
            _split("Exempt")]),
    "US": ("United States", "Tax ID", "Invoice", False, [_split("Sales tax (set your rate)"), _split("Non-taxable")]),
    "GB": ("United Kingdom", "VAT number", "VAT Invoice", True,
           [_split("VAT standard 20%", ("VAT", "20")), _split("VAT reduced 5%", ("VAT", "5")), _split("Zero rated")]),
    "AE": ("United Arab Emirates", "TRN", "Tax Invoice", True,
           [_split("VAT 5%", ("VAT", "5")), _split("Zero rated")]),
    "CA": ("Canada", "GST/HST number", "Invoice", False,
           [_split("GST 5%", ("GST", "5")), _split("HST 13% (Ontario)", ("HST", "13")),
            _split("GST and PST 12% (British Columbia)", ("GST", "5"), ("PST", "7")), _split("Zero rated")]),
    "AU": ("Australia", "ABN", "Tax Invoice", True, [_split("GST 10%", ("GST", "10")), _split("GST free")]),
    "KE": ("Kenya", "KRA PIN", "Tax Invoice", True,
           [_split("VAT 16%", ("VAT", "16")), _split("Zero rated"), _split("Exempt")]),
}
