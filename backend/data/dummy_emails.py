"""
Dummy email documents for RAG retrieval. Simulates ingested emails with action items.
"""

DUMMY_EMAILS = [
    {
        "id": "email_1",
        "from": "sarah@company.com",
        "to": "team@company.com",
        "subject": "Q4 planning follow-up",
        "date": "2025-02-28",
        "body": """Hi team,

Thanks for the discussion today. Here are the action items we agreed on:

1. Please send the revised budget spreadsheet by EOD Friday.
2. Marketing to finalize the campaign copy and share with Legal for review by next Monday.
3. Engineering: can you confirm the API migration timeline and add it to the roadmap doc?

Let me know if anything is unclear.

Thanks,
Sarah""",
    },
    {
        "id": "email_2",
        "from": "mike@vendor.com",
        "to": "you@company.com",
        "subject": "Contract renewal and next steps",
        "date": "2025-03-01",
        "body": """Hi,

Our contract is up for renewal at the end of March. To move forward we need:

- Signed NDA from your side (we sent the draft last week).
- A 30-min call to align on the new pricing tiers. Can you reply with 2–3 time slots that work?
- Confirm whether you want to add the premium support tier so we can include it in the quote.

Looking forward to closing this out.

Best,
Mike""",
    },
    {
        "id": "email_3",
        "from": "jordan@company.com",
        "to": "you@company.com",
        "subject": "Re: Project Alpha launch",
        "date": "2025-03-02",
        "body": """Quick update on Project Alpha:

Design handed off the final assets. Remaining action items:

1. DevOps: set up the staging environment by Wednesday.
2. Product: write the release notes and get approval from Compliance.
3. Everyone: please review the launch checklist in the shared doc and comment by Tuesday noon.

We’ll do a go/no-go on Thursday.

Jordan""",
    },
]


def get_dummy_emails():
    """Return the list of dummy email dicts."""
    return DUMMY_EMAILS
