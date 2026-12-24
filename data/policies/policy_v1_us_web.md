policy_id: POL-V1-US-WEB
policy_version: 1.0
effective_from: 2026-01-01
effective_until: 2026-06-30
region: US
purchase_channel: Web

# NorthStream Commerce Refund Policy — Version 1.0 (US / Web)

## [POLICY-V1-US-WEB-CLAUSE-01] Return Eligibility Window
Orders placed in the US Web store between 2026-01-01 and 2026-06-30 are eligible for return within **7 calendar days** from the actual confirmed delivery date, inclusive (Days 0 through 7). Policy selection is strictly governed by the original order purchase date.

## [POLICY-V1-US-WEB-CLAUSE-02] Product Condition Requirements
Returned items must be in unopened, unused, or original resalable condition with manufacturer tags intact. Items showing customer-inflicted physical damage or unauthorized tampering are not eligible for standard automated approval and require manual review.

## [POLICY-V1-US-WEB-CLAUSE-03] Required Evidence and Packaging
Valid proof of purchase (order confirmation or receipt) is mandatory for all returns. Original manufacturer packaging is required for **Electronics** and **Home Appliances**. Missing proof of purchase or missing required packaging routes the request to Manual Review.

## [POLICY-V1-US-WEB-CLAUSE-04] Non-Returnable Products and Category Restrictions
**Groceries** (perishables, tea, coffee, oils), **Clearance / Final-Sale** SKUs, customized monogrammed items, and opened **Beauty and Personal Care** products are strictly non-returnable (`is_returnable = 0` or opened seal).

## [POLICY-V1-US-WEB-CLAUSE-05] Missing Delivery Records
If an order lacks a verified delivery date (`delivery_date IS NULL`), the system must never substitute the purchase date. The request must be routed to Manual Review to verify carrier delivery status.
