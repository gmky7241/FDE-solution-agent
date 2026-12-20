# Maple public knowledge inventory

Status: inventory prepared from the verified local extract. Article bodies were later reviewed into an explicit allowlist. Allowlisted articles are marked `REVIEWED_FOR_SEARCH`. Cortex Search was activated for verification and then suspended. See [enterprise_knowledge_allowlist.md](enterprise_knowledge_allowlist.md) and [enterprise_search_activation.md](enterprise_search_activation.md).

ART-055 is internal and excluded from public search. Private customer data is excluded.

## Chunking recommendation

- Public articles reviewed: 54
- Character length min/median/max: 722 / 1099 / 4562
- Median heading count: 4
- Strategy: Keep one retrieval document per published public article. Split only articles longer than 4000 characters on markdown headings. Strip mermaid image blobs and the benchmark canary comment before indexing.

## Articles

| Article ID | Title | Product category | Source filename | Audience | Publication status | Servicing topics | Potential internal or sensitive information | Public search eligibility |
|---|---|---|---|---|---|---|---|---|
| ART-001 | Overview of Maple Payments Platform | platform | art-001-overview-of-maple-payments-platform.md | public | published | payouts, subscriptions, disputes, dashboard | none detected | eligible after review |
| ART-002 | Maple Checkout - Hosted Payment Experience | checkout | art-002-maple-checkout-hosted-payment-experience.md | public | published | checkout, subscriptions, security | none detected | eligible after review |
| ART-003 | Maple Billing - Subscriptions & Recurring Payments | subscriptions | art-003-maple-billing-subscriptions-recurring-payments.md | public | published | subscriptions | contract_or_msa | eligible after review |
| ART-004 | Maple Payouts & Settlement Timelines | payouts | art-004-maple-payouts-settlement-timelines.md | public | published | refunds, payouts, disputes, webhooks, security, dashboard | none detected | eligible after review |
| ART-005 | Supported Payment Methods & Regional Availability | platform | art-005-supported-payment-methods-regional-availability.md | public | published | checkout, payouts, subscriptions, security, dashboard | none detected | eligible after review |
| ART-006 | Fraud Prevention & Risk Scoring in Maple | security | art-006-fraud-prevention-risk-scoring-in-maple.md | public | published | payouts, subscriptions, disputes, security | none detected | eligible after review |
| ART-007 | Payment Status Lifecycle (Authorized to Captured to Refunded) | refunds | art-007-payment-status-lifecycle-authorized-to-captured-to-refunded.md | public | published | refunds, payouts, disputes | none detected | eligible after review |
| ART-008 | Charge Reversal & Error Handling | platform | art-008-charge-reversal-error-handling.md | public | published | refunds, security | none detected | eligible after review |
| ART-009 | Customizing Maple Checkout Branding | checkout | art-009-customizing-maple-checkout-branding.md | public | published | checkout, subscriptions | none detected | eligible after review |
| ART-010 | Local Currency Display & FX Conversion Behavior | platform | art-010-local-currency-display-fx-conversion-behavior.md | public | published | payouts | none detected | eligible after review |
| ART-011 | Storing and Updating Saved Payment Methods | platform | art-011-storing-and-updating-saved-payment-methods.md | public | published | subscriptions, dashboard | none detected | eligible after review |
| ART-012 | Using Maple with Mobile Apps (iOS & Android) | platform | art-012-using-maple-with-mobile-apps-ios-android.md | public | published | security | none detected | eligible after review |
| ART-013 | Creating Subscription Plans in Maple | subscriptions | art-013-creating-subscription-plans-in-maple.md | public | published | subscriptions | none detected | eligible after review |
| ART-014 | Handling Seat-Based Pricing Adjustments | platform | art-014-handling-seat-based-pricing-adjustments.md | public | published | subscriptions | none detected | eligible after review |
| ART-015 | How Maple Calculates Proration During Plan Changes | platform | art-015-how-maple-calculates-proration-during-plan-changes.md | public | published | subscriptions, disputes | none detected | eligible after review |
| ART-016 | Viewing and Downloading Invoices | subscriptions | art-016-viewing-and-downloading-invoices.md | public | published | subscriptions, webhooks, dashboard | internal_audience_marker | eligible after review |
| ART-017 | Usage-Based Billing in Maple | subscriptions | art-017-usage-based-billing-in-maple.md | public | published | subscriptions, dashboard | none detected | eligible after review |
| ART-018 | Maple Customer Portal Overview | dashboard | art-018-maple-customer-portal-overview.md | public | published | subscriptions, security, dashboard | none detected | eligible after review |
| ART-019 | Allowing Customers to Update Billing Details | subscriptions | art-019-allowing-customers-to-update-billing-details.md | public | published | subscriptions, security, dashboard | none detected | eligible after review |
| ART-020 | Subscription Cancellation & Reactivation Workflows | subscriptions | art-020-subscription-cancellation-reactivation-workflows.md | public | published | subscriptions | none detected | eligible after review |
| ART-021 | Requesting a Refund in Maple | refunds | art-021-requesting-a-refund-in-maple.md | public | published | refunds, subscriptions, disputes, webhooks, dashboard | none detected | eligible after review |
| ART-022 | Partial Refund Processing Flows | refunds | art-022-partial-refund-processing-flows.md | public | published | refunds, subscriptions | none detected | eligible after review |
| ART-023 | Chargeback & Dispute Response Timelines | disputes | art-023-chargeback-dispute-response-timelines.md | public | published | refunds, disputes, dashboard | none detected | eligible after review |
| ART-024 | Understanding Monthly Recurring Revenue (MRR) in Maple | platform | art-024-understanding-monthly-recurring-revenue-mrr-in-maple.md | public | published | subscriptions, dashboard | arr_or_mrr | eligible after review |
| ART-025 | Churn Metrics & Subscription Lifecycle Reporting | subscriptions | art-025-churn-metrics-subscription-lifecycle-reporting.md | public | published | subscriptions | none detected | eligible after review |
| ART-026 | Revenue Recognition & Financial Reporting in Maple | platform | art-026-revenue-recognition-financial-reporting-in-maple.md | public | published | subscriptions, dashboard | none detected | eligible after review |
| ART-027 | Maple Dashboard Overview | dashboard | art-027-maple-dashboard-overview.md | public | published | refunds, payouts, subscriptions, disputes, dashboard | none detected | eligible after review |
| ART-028 | Managing User Roles & Permissions | platform | art-028-managing-user-roles-permissions.md | public | published | refunds, payouts, subscriptions, webhooks, security, dashboard | api_secret | eligible after review |
| ART-029 | Generating API Keys & Test Mode Usage | integrations | art-029-generating-api-keys-test-mode-usage.md | public | published | security | api_secret | eligible after review |
| ART-030 | Webhook Events & Signature Verification | integrations | art-030-webhook-events-signature-verification.md | public | published | refunds, payouts, subscriptions, disputes, webhooks | none detected | eligible after review |
| ART-031 | Payment Intent API - Full Reference | integrations | art-031-payment-intent-api-full-reference.md | public | published | security | none detected | eligible after review |
| ART-032 | Charge Object API Reference | integrations | art-032-charge-object-api-reference.md | public | published | refunds, disputes | none detected | eligible after review |
| ART-033 | Refund Object API Reference | refunds | art-033-refund-object-api-reference.md | public | published | refunds, subscriptions | none detected | eligible after review |
| ART-034 | Customer Object API Reference | integrations | art-034-customer-object-api-reference.md | public | published | checkout, subscriptions, dashboard | none detected | eligible after review |
| ART-035 | Maple JS SDK Integration Guide | integrations | art-035-maple-js-sdk-integration-guide.md | public | published | checkout, security | none detected | eligible after review |
| ART-036 | Server-Side Integration (Node, Python, Java) | platform | art-036-server-side-integration.md | public | published | refunds, subscriptions, webhooks, security | api_secret | eligible after review |
| ART-037 | Hosted Checkout vs Custom UI - Decision Guide | checkout | art-037-hosted-checkout-vs-custom-ui-decision-guide.md | public | published | checkout, security | none detected | eligible after review |
| ART-038 | Building Custom Payment Forms with Elements | platform | art-038-building-custom-payment-forms-with-elements.md | public | published | checkout, security | none detected | eligible after review |
| ART-039 | Securely Handling Card Data (PCI-DSS Compliance) | security | art-039-securely-handling-card-data-pci-compliance.md | public | published | checkout, subscriptions, security, dashboard | internal_audience_marker, api_secret | eligible after review |
| ART-040 | Multi-Currency Pricing & Settlement Options | platform | art-040-multi-currency-pricing-settlement-options.md | public | published | checkout, payouts | none detected | eligible after review |
| ART-041 | Platform & Marketplace Payments Overview | platform | art-041-platform-marketplace-payments-overview.md | public | published | payouts | none detected | eligible after review |
| ART-042 | KYC & Business Verification Requirements | platform | art-042-kyc-business-verification-requirements.md | public | published | payouts, security, dashboard | none detected | eligible after review |
| ART-043 | Tax Handling for Subscriptions | subscriptions | art-043-tax-handling-for-subscriptions.md | public | published | checkout, subscriptions | internal_audience_marker | eligible after review |
| ART-044 | Failed Payment Retry Logic & Dunning Strategy | platform | art-044-failed-payment-retry-logic-dunning-strategy.md | public | published | subscriptions, dashboard | none detected | eligible after review |
| ART-045 | Exporting Financial Data (CSV/BI) | platform | art-045-exporting-financial-data-csv-bi.md | public | published | refunds, payouts, subscriptions, disputes | arr_or_mrr | eligible after review |
| ART-046 | Creating Embedded Payment Links | platform | art-046-creating-embedded-payment-links.md | public | published | checkout, subscriptions, security, dashboard | none detected | eligible after review |
| ART-047 | Testing Payment Scenarios (Success/Failure/3DS) | platform | art-047-testing-payment-scenarios.md | public | published | checkout, refunds, disputes, webhooks, security | none detected | eligible after review |
| ART-048 | 3D Secure Authentication Flows | security | art-048-3d-secure-authentication-flows.md | public | published | checkout, payouts, security | none detected | eligible after review |
| ART-049 | Managing Disputes in the Maple Dashboard | disputes | art-049-managing-disputes-in-maple-dashboard.md | public | published | disputes, dashboard | none detected | eligible after review |
| ART-050 | Service Availability & Uptime Status Monitoring | platform | art-050-service-availability-uptime-status-monitoring.md | public | published | webhooks, dashboard | internal_audience_marker | eligible after review |
| ART-051 | Country-wise Payment Method Support Matrix | platform | art-051-country-wise-payment-method-support-matrix.md | public | published | checkout, payouts, subscriptions, security | none detected | eligible after review |
| ART-052 | Maple Pricing & Plan Comparison | platform | art-052-maple-pricing-and-plan-comparison.md | public | published | subscriptions | none detected | eligible after review |
| ART-053 | Subscription Proration Rules & Edge Cases | subscriptions | art-053-subscription-proration-rules-and-edge-cases.md | public | published | subscriptions | none detected | eligible after review |
| ART-054 | Language & Localization Support in Maple | platform | art-054-language-and-localization-support-in-maple.md | public | published | checkout, subscriptions, dashboard | none detected | eligible after review |
| ART-055 | Plan Versioning — Enterprise Pricing Plan Migrations | platform | art-055-plan-versioning-enterprise-pricing-migrations.md | internal | published | refunds, subscriptions, disputes, webhooks, security, dashboard | internal_audience_marker, enterprise_pricing, contract_or_msa, api_secret | excluded |

## Search setup

Prepared SQL is in `sql/enterprise/11_search_setup.sql`. Do not execute the Cortex Search service creation until this inventory is approved.

