"""
Anonymized test fixtures for Indian bank SMS formats and grocery/retail receipts.
Contains strictly synthetic sample data (no real personal financial details).
"""

SYNTHETIC_SMS_FIXTURES = {
    "axis_card": (
        "Spent INR 450.00 on Axis Bank Credit Card no. XX1234 at SWIGGY INSTAMART on "
        "20-11-26 14:32:10. Avl Limit: INR 85,550.00. Not you? Call 18001035577."
    ),
    "axis_upi": (
        "INR 185.00 debited from A/c no. XX9876 on 21-11-26 at 09:15. "
        "Info: UPI/P2M/432109876543/BLINKIT. Avl Bal: INR 24,815.00 - Axis Bank"
    ),
    "idfc_first_upi": (
        "Your A/c XX4321 is debited by Rs. 320.00 on 22/11/2026 at 18:45 via UPI to ZEPTO. "
        "Available Bal: Rs. 19,680.50. IDFC FIRST Bank"
    ),
    "hdfc_card": (
        "Spent Rs.1,249.50 On HDFC Bank Card 4321 At AMAZON INDIA On 2026-11-19:20:10:00. "
        "Avl Lmt Rs.1,48,750.50. Not You? Call 18002586161"
    ),
    "hdfc_upi": (
        "Amt Sent Rs.64.00 From HDFC Bank A/C *5544 To AMUL PARLOUR On 23-11-26. "
        "Ref 6328192011. Avl Bal Rs.12,400.00"
    ),
    "indusind_card": (
        "INR 799.00 spent on IndusInd Bank Credit Card XX7788 at APOLLO PHARMACY on 24-11-26 11:20. "
        "Avail Credit Limit: INR 92,000.00."
    ),
    "icici_debit": (
        "ICICI Bank Acct XX6611 debited for Rs 540.00 on 25-Nov-26; "
        "UBER INDIA credited. Info: UPI/112233445566/UBER. Avl Bal Rs 31,200.00."
    ),
    "balance_only_alert": (
        "Dear Customer, Available Bal in your Axis Bank A/c XX1234 as on 25-11-26 is INR 45,230.00. "
        "Available Credit Limit is INR 1,50,000.00."
    ),
    "refund_credit": (
        "INR 250.00 credited to HDFC Bank A/c XX5544 on 25-11-26 towards refund from ZOMATO. "
        "Avl Bal INR 12,650.00."
    ),
    "otp_alert": (
        "123456 is the OTP for your ICICI Bank Credit Card XX6611 txn of Rs. 2,500.00 at FLIPKART. "
        "Do not share OTP."
    ),
}

SYNTHETIC_RECEIPT_OCR_TEXT = """
FRESH MART SUPERMARKET
GSTIN: 29ABCDE1234F1Z5
Bill No: FM-2026-8841
Date: 2026-11-20  Time: 10:15
AMUL TAAZA TONED MILK 1L   1  60.00   60.00
BROWN EGGS 6 PCS            1  75.00   75.00
Sub Total                             135.00
Discount (PROMO10)                    -10.00
Delivery Charge                        15.00
CGST 2.5%                               3.50
SGST 2.5%                               3.50
Grand Total                           147.00
Paid via UPI
""".strip()
