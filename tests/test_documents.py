"""Tests for documents: classification + deterministic extraction."""

import unittest

from claimsagent.documents import (
    classify,
    document_total,
    extract_fields,
    process_document,
)
from claimsagent.models import ClaimDocument


class TestClassify(unittest.TestCase):
    def test_repair_estimate(self):
        self.assertEqual(
            classify("Repair estimate\nLabor $500.00\nParts $300.00"), "repair_estimate"
        )

    def test_police_report(self):
        self.assertEqual(
            classify("Police report: responding officer on scene, case number 42."),
            "police_report",
        )

    def test_medical_bill(self):
        self.assertEqual(
            classify("Hospital bill for emergency room treatment and physician fees."),
            "medical_bill",
        )

    def test_photos_report(self):
        self.assertEqual(
            classify("Photo report: 12 inspection photos of the damage."),
            "photos_report",
        )

    def test_invoice(self):
        self.assertEqual(
            classify("Invoice total $2,450.00. Amount due upon receipt."),
            "invoice",
        )

    def test_unknown(self):
        self.assertEqual(classify("The weather was fine that day."), "unknown")


class TestExtractFields(unittest.TestCase):
    def test_amounts(self):
        fields = extract_fields("Labor $1,200.00 and parts $600.00, total $1,800.00.")
        self.assertEqual(fields["amounts"], [1200.0, 600.0, 1800.0])

    def test_amounts_without_cents(self):
        fields = extract_fields("Total $2,450.")
        self.assertEqual(fields["amounts"], [2450.0])

    def test_iso_dates(self):
        fields = extract_fields("Loss on 2026-11-03, estimate dated 2026-11-05.")
        self.assertEqual(fields["dates"], ["2026-11-03", "2026-11-05"])

    def test_long_form_dates_normalised(self):
        fields = extract_fields("Signed November 3, 2026.")
        self.assertEqual(fields["dates"], ["2026-11-03"])

    def test_parties(self):
        fields = extract_fields("Claimant: Maya Chen\nPolicyholder: Maya Chen\n")
        self.assertEqual(fields["parties"], ["Maya Chen", "Maya Chen"])

    def test_vendor(self):
        fields = extract_fields("Vendor: Harbor Auto Body\nRepairs $100.00")
        self.assertEqual(fields["vendor"], "Harbor Auto Body")

    def test_no_vendor(self):
        fields = extract_fields("Just some prose.")
        self.assertIsNone(fields["vendor"])
        self.assertEqual(fields["amounts"], [])

    def test_references(self):
        fields = extract_fields("Invoice No.: INV-8841\nAmount due $100.00")
        self.assertEqual(fields["references"].get("invoice no."), "INV-8841")


class TestProcessDocument(unittest.TestCase):
    def test_process_classifies_and_extracts(self):
        doc = ClaimDocument(
            doc_id="D1", claim_id="CLM-1", kind="unknown",
            raw_text="Invoice\nVendor: Harbor Auto Body\nAmount due $2,450.00",
        )
        process_document(doc)
        self.assertEqual(doc.kind, "invoice")
        self.assertEqual(doc.extracted["vendor"], "Harbor Auto Body")
        self.assertEqual(doc.extracted["amounts"], [2450.0])

    def test_process_keeps_explicit_kind(self):
        doc = ClaimDocument(
            doc_id="D1", claim_id="CLM-1", kind="police_report",
            raw_text="Officer on scene.",
        )
        process_document(doc)
        self.assertEqual(doc.kind, "police_report")

    def test_document_total(self):
        doc = ClaimDocument(doc_id="D1", claim_id="CLM-1", raw_text="")
        doc.extracted = {"amounts": [100.0, 2500.0, 300.0]}
        self.assertEqual(document_total(doc), 2500.0)

    def test_document_total_none(self):
        doc = ClaimDocument(doc_id="D1", claim_id="CLM-1", raw_text="")
        doc.extracted = {"amounts": []}
        self.assertIsNone(document_total(doc))


if __name__ == "__main__":
    unittest.main()
