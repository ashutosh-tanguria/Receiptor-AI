# Payments, groups and capture

## Canonical workspace ledger

Every receipt, verified credit note and user-entered expense contributes through the canonical receipt snapshot. Each record keeps its original currency and uses the existing Decimal and historical FX rules. A manually entered expense has explicit user-confirmed fields and an original JSON entry record. Parsed receipts retain their original images and documents. Documents outside the reporting period, pending fields, duplicate claims and imports remain visible with their actual inclusion state.

A payment confirmation or a dated history screenshot can produce multiple records from one original. Each record keeps the parent receipt ID, page and the actual OCR evidence IDs for supported fields. The CSV importer accepts at most 50 rows per batch, provides column preview, retains original UTF-8 content privately, and preserves row numbers and malformed or ambiguous records. Public fields show masked references. Obscured reference fragments never identify a shared transfer.

Reconciliation proposes links using original currency, amount, normalized merchant and transaction dates within seven days. A full shared reference with the same date, amount, currency, direction and status groups evidence for a single transfer. Conflicting completed rows with the same reference require review. The user confirms or rejects suggestions. Unlinking releases payment coverage without changing the receipt total. Verified receipts may receive multiple partial debit links up to the source total. Explicit incoming refunds can support a verified negative credit note. Failed, pending and ordinary incoming transfers stay held. Order confirmations stay held until other documents supply a canonical expense. Cancelled orders do not create a refund.

## Group obligations

Groups use a single ISO currency and verified positive expenses in that original currency. An expense may contribute all or part of its value to one group. Assigning it touches only group obligations and preserves the single workspace contribution.

The server calculates shares in integer minor units. Equal, percentage and weighted shares use largest remainders, resolving ties by participant order. INR 100 split three ways becomes INR 33.34, INR 33.33 and INR 33.33. Exact amounts must add up to the allocated total, percentages must sum to 100, and selected items are split among their assigned participants. An adjustment between the entered line-item subtotal and allocated receipt total is apportioned in proportion to each participant's item shares. The preview shows that adjustment and the unfunded amount.

A participant can pay without owing a share. Confirmed settlements move the sender's and receiver's net balances by equal and opposite amounts. Pending transfers leave balances as recorded until confirmation. Recorded transfers can be reversed with history. A participant’s net includes merchant payments, owed share, advances, repayments and confirmed settlements. The group cash ledger tracks advances, fund-paid expenses, returns and reimbursements. These transfers do not contribute merchant spending. The system checks available cash and rejects reimbursement beyond the recorded payer amount. Receipt corrections that make an allocation stale pause settlement confirmation until review.

A group statement includes its own revision fingerprint, source receipt IDs, amounts, balances and recorded transfers. The assistant reads the same group view for balance and fund questions. Initial groups support named participants under the workspace owner’s guest authorization. Member sign-in and cross-currency settlement are outside this release.

## Persistence and operational limits

Schema 4 adds transaction import and reconciliation decisions. Schema 5 adds groups, allocations and transfer events. Schema 6 adds bot pairing, bindings and durable update identifiers. Schema 7 adds private CSV originals. PostgreSQL enables row-level security and revokes app-table grants from the Data API roles. Workspace authorization, explicit versions and request keys cover mutations. Reconciliation and group events preserve history. Workspace deletion removes child records and their original attachments.

Telegram accepts private-chat JPG, PNG and PDF submissions after one-time web pairing. The server stores a short-lived hash, compares the webhook secret, checks binding on intake and checks it again before queueing. Duplicated update IDs create one accepted job. The `/status` command reports processing and review, and `/report` exports the current workspace CSV to the paired chat. Result notifications require that you check the reference. Live bot and physical-device checks need the owner's test bot and a compatible device.

The web share target receives one supported file in a compatible browser and passes it to the app for confirmation. It keeps the file temporarily in memory and may lose it if the browser restarts its worker. Use the file picker for unsupported platforms. The offline shell caches a public reconnect page and uses online APIs for OCR, authentication, previews and reports.

Free-tier Gemini, Groq and OpenRouter account limits vary. The service enforces local per-workspace and global call limits and uses source-backed OCR when configured routes fail. Keep sensitive material out of demo uploads. [Provider and bot setup](../OWNER_SETUP.md)


## Accounts and group access

Save a guest workspace from **Account** in its original browser tab. The workspace keeps its receipt IDs, splits, history and Telegram binding. In **Shared expenses → Group access**, group owners can invite a named participant using a 24-hour, one-use link, revoke an unused link or remove membership. Members retain their personal workspaces and can allocate their own verified receipts, see group balances and propose contributions or settlements for owner confirmation. Group views share allocation values. Original documents remain privately scoped to their owners.

## Business claims

Open **Business** from an account workspace. The business administrator assigns employee, manager or finance roles using a colleague’s Receiptor account ID. Set category limits, restricted categories, a receipt policy and an optional finance threshold in the business currency. An employee saves a claim against one existing receipt and submits it after financial verification. A manager records a decision and explains any policy exception. Finance reviews above the configured threshold and can record reimbursement after approval. Submitted claims share only their chosen supporting document with the authorized business reviewers. Claim and reimbursement events do not change merchant spending.

## Accounting export

In **Reports → Accounting export**, select dates, currency and refund handling. Preview the eligible ledger rows and resolve any missing historical FX before downloading. The generic CSV retains original amounts, known tax, blank unknown tax, references and the ledger fingerprint. Zoho Books exports use manual expense-field mapping and positive expenses. QuickBooks uses the three-column bank-upload layout, with negative expenses and positive refunds. TallyPrime XML uses balanced journal vouchers and pre-existing ledgers in the same base currency. Target files are locally generated and structurally checked. Imports into the named products remain unverified. [Zoho Books](https://www.zoho.com/in/books/help/expense/basic-functions.html#import-expenses) · [QuickBooks](https://quickbooks.intuit.com/learn-support/en-global/help-article/bank-transactions/format-csv-files-excel-bank-transactions-quickbooks/L4BjLWckq_ROW_en) · [TallyPrime](https://help.tallysolutions.com/sample-xml/)
