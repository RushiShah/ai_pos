# Universal AI-Powered POS & Business Operations Platform {#universal-ai-powered-pos--business-operations-platform}

## Master Product Requirements Document (PRD)

**Document type:** Product Requirements & Functional Specification\
**Status:** Initial master baseline --- to be refined during discovery\
**Product vision:** A modular, AI-powered point-of-sale and business
operations platform for businesses across multiple industries, locations
and countries.

------------------------------------------------------------------------

## 1. Product Overview {#1-product-overview}

Build a modern, secure, scalable, multi-tenant POS and business
management platform. The platform must support common business
operations through a universal core and optional industry-specific
modules.

It must not be designed as a billing application with unrelated features
bolted on. POS and checkout are the central transaction engine of a
broader business operating platform.

The product should be configurable for different business types without
maintaining a separate codebase for each industry. A tenant should
activate the modules, workflows, terminology, fields, taxes, payment
methods and integrations relevant to its business.

### 1.1 Product objectives {#11-product-objectives}

-   Provide fast, reliable checkout for in-store and service businesses.
-   Manage products, services, stock, suppliers, customers, staff and
    locations.
-   Support multiple branches, warehouses, registers and legal entities.
-   Provide reliable offline POS operation and synchronization.
-   Offer meaningful operational, financial and business analytics.
-   Embed AI capabilities that explain business performance and assist
    with permitted workflows.
-   Support country-specific localization, tax rules, currencies and
    compliance integrations.
-   Offer the platform as SaaS, with a future option for approved
    self-hosted deployments.
-   Provide secure APIs, webhooks and integration capabilities.

### 1.2 Product principles {#12-product-principles}

1.  Universal core, configurable industry modules.
2.  API-first and integration-friendly.
3.  Offline-capable checkout, designed from the beginning.
4.  Financial correctness and auditability over convenience.
5.  AI assists people; sensitive actions require authorization and,
    where configured, approval.
6.  Tenant data must be isolated and access must be least-privilege.
7.  Usable on touch screens, keyboard-driven workstations and mobile
    devices.
8.  Localization must be configuration- and jurisdiction-aware, not
    hardcoded.

------------------------------------------------------------------------

## 2. Target Users and Business Types {#2-target-users-and-business-types}

### 2.1 Target business segments {#21-target-business-segments}

The platform should be capable of serving:

-   Retail shops and specialty stores
-   Supermarkets, grocery and convenience stores
-   Restaurants, cafes, quick-service restaurants and food trucks
-   Hotels and hospitality outlets
-   Salons, spas and wellness businesses
-   Pharmacies and health-product retailers, subject to applicable
    regulatory requirements
-   Electronics and appliance retailers
-   Fashion, footwear and apparel stores
-   Wholesale, distributors and B2B merchants
-   Gyms, fitness studios and membership businesses
-   Repair shops and warranty/service centers
-   Appointment-based and other service businesses
-   Multi-channel merchants with online and physical sales

Not every industry module needs to be included in the first release. The
core architecture must make later modules possible without major
redesign.

### 2.2 User personas {#22-user-personas}

-   Platform Super Administrator
-   Platform Support / Operations Agent
-   Business Owner / Tenant Administrator
-   Head Office Administrator
-   Branch Manager
-   Store Manager
-   Cashier / POS Operator
-   Sales Associate
-   Inventory Manager
-   Warehouse Operator
-   Purchasing Manager
-   Supplier / Vendor Portal User (optional)
-   Accountant / Finance User
-   HR / Staff Manager
-   Restaurant Waiter / Server
-   Kitchen Staff
-   Customer
-   Auditor / Read-only User

### 2.3 Role-based access control {#23-role-based-access-control}

The system must provide:

-   Role-based permissions at platform, tenant, legal entity, branch,
    warehouse and register levels.
-   Permission granularity for view, create, edit, approve, void,
    refund, export and administer.
-   Scope restrictions so a user only sees permitted businesses,
    branches, registers and data.
-   Custom roles and permission templates.
-   Separation of duties for sensitive workflows.
-   Manager PIN or authenticated approval for configured actions.
-   Temporary elevated permissions with audit logging.
-   Session management, device/session revocation and optional MFA.
-   A permission preview or "effective access" view for administrators.

------------------------------------------------------------------------

## 3. Product Architecture and Module Strategy {#3-product-architecture-and-module-strategy}

### 3.1 Universal core {#31-universal-core}

The universal core should include:

-   Tenant and business management
-   Authentication and authorization
-   Locations, branches, warehouses and registers
-   Product and service catalog
-   POS, sales and orders
-   Payments and refunds
-   Inventory ledger
-   Customers
-   Suppliers and purchasing foundations
-   Taxes and pricing
-   Employees and shifts
-   Notifications
-   Reporting foundations
-   Audit trail
-   Configuration engine
-   Integration and API framework
-   Offline data and synchronization foundations

### 3.2 Optional industry modules {#32-optional-industry-modules}

Industry modules extend the core rather than duplicate it.

-   Retail and grocery
-   Restaurant and food service
-   Hospitality
-   Salon, spa and appointments
-   Pharmacy / regulated retail
-   Wholesale and B2B
-   Repair, service and warranty
-   Gym, club and memberships

Each module must declare its features, configuration, permissions, data
extensions, screens, reports and dependencies.

### 3.3 Feature activation {#33-feature-activation}

-   Administrators can activate or deactivate available modules
    according to their plan and permissions.
-   Module activation must not delete historical data.
-   Dependencies must be checked before activation or deactivation.
-   Features unavailable under a subscription plan must be clearly
    identified.
-   The user interface should hide irrelevant features while retaining a
    discoverable path to enable eligible modules.

------------------------------------------------------------------------

## 4. UI/UX and Visual Design Requirements {#4-uiux-and-visual-design-requirements}

**This is a mandatory product requirement, not an optional styling
preference.** The application must look modern, polished, welcoming and
professional. The visual direction should use a light green, green or
orange-based theme. Avoid a dated, crowded or generic legacy POS
appearance.

### 4.1 Theme direction {#41-theme-direction}

Create a cohesive design system with selectable theme presets:

1.  **Fresh Green (recommended default):** light green surfaces, deep
    green primary actions, neutral backgrounds and restrained success
    accents.
2.  **Modern Green:** stronger green brand identity with white or
    warm-neutral surfaces.
3.  **Warm Orange:** orange primary actions and highlights with balanced
    neutral surfaces.

The default should be a light, clean interface with a green identity.
Orange may be used as an alternative brand preset or for selected
highlights. Do not use green and orange everywhere at once.

Suggested starting palette (design tokens may be refined during UI
design):

  Token            Suggested value   Usage
  ---------------- ----------------- -------------------------------------------------
  Primary          `#218C5A`         Main actions, selected navigation, key controls
  Primary dark     `#176B45`         Hover/pressed states, strong emphasis
  Primary light    `#E8F5ED`         Selected rows, soft backgrounds, chips
  Accent orange    `#F28C28`         Secondary emphasis, promotions, attention
  Accent light     `#FFF1E2`         Soft orange surfaces
  App background   `#F7F9F7`         Main page background
  Surface          `#FFFFFF`         Cards, dialogs, panels
  Text primary     `#202923`         Main content
  Text secondary   `#68746D`         Supporting text
  Border           `#E3EAE5`         Dividers and outlines
  Success          `#218C5A`         Successful states
  Warning          `#D98A19`         Warnings
  Danger           `#D64545`         Errors and destructive actions

All colors must meet accessible contrast requirements. Color must never
be the only way to communicate status.

### 4.2 Visual quality {#42-visual-quality}

-   Use a consistent typography scale, spacing system, icon style,
    border radius and elevation system.
-   Prefer clean layouts, generous whitespace and clear visual
    hierarchy.
-   Use readable data tables with sticky headers where useful, sorting,
    filtering, pagination and column controls.
-   Use cards and charts selectively; do not turn every data element
    into a card.
-   Use clear empty states, loading states, skeletons, validation
    messages and error recovery.
-   Provide consistent modal, drawer, toast, confirmation and dropdown
    patterns.
-   Use meaningful icons with text labels for important actions.
-   Support light theme first; dark theme may be added as a later
    enhancement.
-   Avoid excessive gradients, unnecessary animations, visual clutter
    and tiny text.
-   Provide a customizable business logo, brand name and optional accent
    color while preserving accessibility.

### 4.3 POS screen UX {#43-pos-screen-ux}

The checkout screen must prioritize speed and low interaction count.

-   Large touch-friendly controls and product tiles.
-   Fast product search and barcode-first workflow.
-   Clearly visible cart, quantity, price, tax, discount and payable
    total.
-   Easy customer selection and customer creation.
-   Prominent payment and complete-sale actions.
-   Keyboard shortcuts for desktop operators.
-   Configurable product grid, category navigation and quick keys.
-   Responsive layout for desktop, tablet and supported mobile devices.
-   Clear indication of online/offline state and synchronization status.
-   Avoid unnecessary navigation away from checkout.

### 4.4 Responsive behavior and accessibility {#44-responsive-behavior-and-accessibility}

-   Responsive layouts for desktop, tablet and mobile.
-   Touch targets sized for practical use in stores.
-   Keyboard navigation and visible focus states.
-   Screen-reader-friendly labels and semantic controls.
-   Accessible contrast and non-color status indicators.
-   Locale-aware date, number, currency and text direction support.
-   Support for long product names and translated labels without layout
    breakage.

### 4.5 UX deliverables {#45-ux-deliverables}

Before full implementation, create:

-   Design tokens and component library.
-   Admin dashboard design.
-   POS checkout design.
-   Product, inventory, customer and reporting screens.
-   Mobile/tablet responsive layouts.
-   Reusable form, table, filter, chart and navigation components.
-   Clickable prototype for the highest-priority workflows.

------------------------------------------------------------------------

## 5. Tenant, Business and Organization Management {#5-tenant-business-and-organization-management}

-   Tenant registration and onboarding.
-   Business profile, legal name, trading name and contact details.
-   Business type and enabled industry modules.
-   Legal entities and tax registrations.
-   Multiple branches and locations.
-   Multiple warehouses and stock locations.
-   Multiple POS registers and devices.
-   Business hours, holidays and time zones.
-   Default currency, locale, language and number formats.
-   Business logo and receipt/invoice branding.
-   Branch-specific settings and overrides.
-   Consolidated head-office view.
-   Tenant suspension, closure and data export workflows.
-   Tenant-level configuration and feature entitlements.

A tenant represents an isolated customer organization. The model must
also support a tenant with multiple legal entities, branches and
warehouses.

------------------------------------------------------------------------

## 6. Authentication, Security and User Management {#6-authentication-security-and-user-management}

-   Email/password authentication.
-   Optional passwordless or SSO authentication.
-   MFA support and enforcement policies.
-   Password reset and account recovery.
-   Session timeout and device management.
-   User invitation, activation, deactivation and offboarding.
-   Role and permission management.
-   Branch, warehouse and register assignment.
-   Login history and security events.
-   Rate limiting and brute-force protection.
-   Secure secrets and token handling.
-   Audit logs for privileged changes.
-   Optional IP/device restrictions for enterprise tenants.

Never store raw payment card data unless the platform is specifically
certified and designed to do so. Prefer tokenized payment-provider
integrations and applicable PCI-compliant flows.

------------------------------------------------------------------------

## 7. Product and Service Catalog {#7-product-and-service-catalog}

### 7.1 Product management {#71-product-management}

-   Create, view, update, archive and restore products.
-   Product name, description, SKU, barcode and internal reference.
-   Categories, subcategories, brands and tags.
-   Product images and attachments.
-   Product type: physical, service, digital, bundle, kit or composite.
-   Product attributes and custom fields.
-   Variants such as size, color, style and material.
-   Multiple barcodes per product/variant.
-   Unit of measure and conversion rules.
-   Cost price, retail price, wholesale price and margin.
-   Tax category and tax-inclusive/exclusive pricing.
-   Supplier and preferred supplier mapping.
-   Product status and availability by location.
-   Bulk import/export with validation and error report.
-   Duplicate detection and SKU/barcode uniqueness rules.

### 7.2 Pricing {#72-pricing}

-   Default selling price.
-   Branch-specific price.
-   Customer-group price.
-   Wholesale and tiered pricing.
-   Effective-dated price lists.
-   Promotional pricing.
-   Minimum and maximum permitted price.
-   Price override permission and approval.
-   Cost and margin visibility restricted by role.
-   Price history and audit trail.

### 7.3 Bundles and composite products {#73-bundles-and-composite-products}

-   Fixed bundles and configurable bundles.
-   Component product quantities.
-   Bundle pricing and discount allocation.
-   Ingredient/component deduction rules.
-   Availability based on component stock.
-   Returns and partial bundle handling rules.

------------------------------------------------------------------------

## 8. POS, Checkout and Sales Management {#8-pos-checkout-and-sales-management}

### 8.1 Checkout {#81-checkout}

-   Fast product lookup by name, SKU or barcode.
-   Barcode scanner support.
-   Product/category tiles and quick keys.
-   Add, remove and change quantity.
-   Line-level and order-level discounts.
-   Authorized price overrides.
-   Tax calculation and rounding rules.
-   Customer selection and walk-in sale.
-   Notes and custom sale fields.
-   Save draft, hold, park and resume transaction.
-   Suspend and cancel transaction with reason.
-   Quote/estimate and convert to sale.
-   Sales order and invoice workflows where enabled.
-   Multiple order types.
-   Configurable receipt and invoice numbering.
-   Cashier, register, branch and shift attribution.
-   Reprint receipt with audit record.
-   Email/SMS/WhatsApp receipt through configured providers.

### 8.2 Payments {#82-payments}

-   Cash.
-   Card terminal/provider integration.
-   UPI and QR payments where supported.
-   Bank transfer.
-   Gift card.
-   Store credit.
-   Wallet.
-   Configurable external payment methods.
-   Split tender across multiple methods.
-   Partial payment and balance due.
-   Deposits and advance payments.
-   Payment authorization/capture/refund lifecycle where supported.
-   Payment failure and retry handling.
-   Idempotency to prevent duplicate charges.
-   Payment reconciliation and provider reference tracking.
-   Cash received and change due.
-   Payment fees and settlement reporting.

Payment method availability must be configurable by country, branch and
provider. Never represent a payment as successful until the payment
provider or approved local workflow confirms it.

### 8.3 Sales orders and transaction lifecycle {#83-sales-orders-and-transaction-lifecycle}

-   Draft, held, pending, completed, partially paid, cancelled and
    refunded states as appropriate.
-   Immutable transaction identifiers.
-   Transaction line snapshots of product description, SKU, price and
    tax at sale time.
-   Order history and searchable transaction register.
-   Sales channel attribution: in-store, online, delivery, phone or
    other.
-   Fulfilment status where relevant.
-   Manager approval for configured actions.

### 8.4 Returns, refunds and exchanges {#84-returns-refunds-and-exchanges}

-   Full and partial returns.
-   Return by receipt, order number or permitted customer lookup.
-   Return reason and condition.
-   Restock, quarantine, damaged or non-stock return disposition.
-   Refund to original tender where possible.
-   Alternative refund method subject to policy and authorization.
-   Store credit.
-   Exchanges and price differences.
-   Return windows and product-specific return policies.
-   Refund approval thresholds.
-   Return and refund audit trail.
-   Link every return/refund to original transaction where applicable.

------------------------------------------------------------------------

## 9. Cash Register and Shift Management {#9-cash-register-and-shift-management}

-   Register setup and assignment.
-   Opening cash float.
-   Cash in/cash out with reason.
-   Paid-in and paid-out transactions.
-   Cash drawer opening rules.
-   Register shift start/end.
-   Expected cash calculation.
-   Actual cash count.
-   Cash variance and explanation.
-   Manager review and approval.
-   Shift-wise payment summary.
-   Cashier performance and transaction count.
-   Register close report (Z report) and interim report (X report) where
    applicable.
-   Reconciliation and audit history.

------------------------------------------------------------------------

## 10. Inventory and Stock Management {#10-inventory-and-stock-management}

### 10.1 Stock ledger {#101-stock-ledger}

-   Maintain a traceable stock movement ledger.
-   Receive, sell, reserve, release, transfer, adjust, return, damage
    and write-off stock.
-   Record quantity, location, reason, source transaction and actor.
-   Prevent unauthorized negative stock; allow configurable policy where
    business rules require it.
-   Support stock availability by branch and warehouse.
-   Reconcile stock ledger with physical counts.

### 10.2 Inventory operations {#102-inventory-operations}

-   Stock on hand, available, reserved and incoming.
-   Multiple warehouses and bins/locations.
-   Inter-branch and inter-warehouse transfers.
-   Transfer request, dispatch, in-transit and receipt.
-   Stock adjustment with reason and approval.
-   Physical stock count and cycle count.
-   Blind counts and variance review.
-   Low-stock and reorder alerts.
-   Reorder points and safety stock.
-   Suggested replenishment.
-   Stock reservation for orders.
-   Damaged, expired and quarantined stock.
-   Inventory aging and valuation.
-   Stock movement history.
-   Inventory reports by item, category, location and period.

### 10.3 Costing and traceability {#103-costing-and-traceability}

Support configurable costing methods where appropriate and
legally/accountingly supported:

-   FIFO.
-   Weighted average cost.
-   Specific identification for serial-controlled goods.
-   FEFO picking for expiry-controlled goods.
-   Batch/lot tracking.
-   Serial number tracking.
-   Expiry and best-before dates.
-   Recall traceability.
-   Consignment stock where required.

Do not assume LIFO is permitted or suitable in every jurisdiction.
Costing method changes must be controlled and historically traceable.

------------------------------------------------------------------------

## 11. Purchasing and Supplier Management {#11-purchasing-and-supplier-management}

-   Supplier profiles and contacts.
-   Supplier terms and payment details.
-   Supplier product catalog and pricing.
-   Purchase requests and approvals.
-   Purchase orders.
-   Partial and complete goods receipt.
-   Goods Received Note (GRN).
-   Supplier invoice capture and matching.
-   Purchase returns and debit notes.
-   Supplier payments and outstanding balances.
-   Purchase cost history.
-   Supplier performance and lead times.
-   Backorder and expected delivery tracking.
-   Three-way matching where required.
-   Import supplier invoices using structured data or AI extraction,
    subject to validation.

------------------------------------------------------------------------

## 12. Customer Relationship Management {#12-customer-relationship-management}

-   Customer profile and contact details.
-   Customer groups and segments.
-   Purchase history and preferences.
-   Multiple addresses.
-   Tax/business identifiers where applicable.
-   Customer notes and communication preferences.
-   Consent and marketing opt-in/opt-out.
-   Customer-specific pricing and discounts.
-   Credit limits and outstanding balances where enabled.
-   Customer wallet and store credit.
-   Loyalty points and tiers.
-   Referral program.
-   Gift cards.
-   Memberships and subscriptions.
-   Birthday/anniversary campaigns where consented.
-   Customer feedback and support history.
-   Duplicate customer detection and merge controls.

Personal data must be collected only where needed, protected by
permissions and retained according to applicable privacy laws and tenant
policy.

------------------------------------------------------------------------

## 13. Promotions, Discounts and Loyalty {#13-promotions-discounts-and-loyalty}

-   Coupon codes.
-   Percentage and fixed-value discounts.
-   Line-level and order-level promotions.
-   Buy X Get Y.
-   Bundle and volume discounts.
-   Customer-group offers.
-   Time-based, seasonal and happy-hour promotions.
-   Branch- and channel-specific campaigns.
-   Promotion stacking and exclusion rules.
-   Usage limits and redemption limits.
-   Loyalty points earning and redemption.
-   Tier-based benefits.
-   Gift cards and gift vouchers.
-   Campaign performance reporting.
-   Approval and audit for manual discounts.

The promotion engine must resolve rule priority and stacking
deterministically and explain the applied discount on the transaction.

------------------------------------------------------------------------

## 14. Employee, Attendance and Commission Management {#14-employee-attendance-and-commission-management}

-   Employee profiles and employment status.
-   Roles, permissions and branch assignments.
-   Attendance and timesheets.
-   Shift scheduling.
-   Clock-in/clock-out integration where supported.
-   Break tracking.
-   Sales attribution.
-   Commission rules by product, category, service or target.
-   Tips and gratuities where relevant.
-   Performance dashboards.
-   Manager approvals.
-   Payroll export/integration.
-   Employee activity audit trail.

Payroll calculation and statutory employment compliance may be provided
through integrations or later dedicated modules; do not claim full
payroll compliance without jurisdiction-specific implementation.

------------------------------------------------------------------------

## 15. Financial Management and Accounting Foundations {#15-financial-management-and-accounting-foundations}

-   Sales and purchase summaries.
-   Income and expense tracking.
-   Expense categories and attachments.
-   Accounts receivable.
-   Accounts payable.
-   Customer and supplier balances.
-   Payment and settlement reconciliation.
-   Cash and bank accounts.
-   Tax summaries.
-   Refund and discount accounting events.
-   Profit and loss reporting foundations.
-   General ledger export/integration.
-   Journal export and accounting mappings.
-   Period closing controls.
-   Financial audit trail.

Financial records must be traceable, balanced where double-entry
accounting is implemented, and protected against silent edits.
Corrections should use reversal/adjustment entries rather than rewriting
finalized financial history.

The platform should integrate with established accounting software
instead of claiming to replace a full accounting/ERP system in the
initial release.

------------------------------------------------------------------------

## 16. Industry-Specific Modules {#16-industry-specific-modules}

### 16.1 Retail and grocery {#161-retail-and-grocery}

-   Fast item lookup and barcode checkout.
-   Weighing scale integration.
-   Variable-weight and price-per-unit products.
-   Shelf labels and barcode label printing.
-   Promotions and loyalty.
-   Store transfers.
-   Replenishment.
-   Batch/expiry support where needed.
-   Self-checkout as a later capability.

### 16.2 Restaurant and food service {#162-restaurant-and-food-service}

-   Menu and menu category management.
-   Modifier groups, add-ons and substitutions.
-   Dine-in, takeaway, pickup and delivery.
-   Table and floor management.
-   Table reservations.
-   Open tickets and split/merge bills.
-   Transfer orders between tables or servers.
-   Kitchen Display System (KDS).
-   Kitchen stations and preparation routing.
-   Order status and preparation timing.
-   Kitchen/receipt printer routing.
-   Recipe and ingredient management.
-   Ingredient-level stock deduction.
-   Food cost and menu margin.
-   Service charges and tips.
-   Discounts, voids and comp approvals.
-   Delivery partner integration.

### 16.3 Salon, spa and appointment businesses {#163-salon-spa-and-appointment-businesses}

-   Service catalog and service duration.
-   Staff skills and service assignment.
-   Appointment calendar.
-   Resource/room management.
-   Booking, rescheduling and cancellation.
-   Deposits and no-show rules.
-   Recurring appointments.
-   Customer preferences and service history.
-   Packages and memberships.
-   Staff commission and tips.
-   Reminder notifications.

### 16.4 Pharmacy and regulated retail {#164-pharmacy-and-regulated-retail}

-   Batch and expiry tracking.
-   FEFO stock handling.
-   Serial/lot traceability where applicable.
-   Recall and quarantine workflows.
-   Restricted product controls.
-   Prescription-related workflows only where legally permitted and
    properly validated.
-   Jurisdiction-specific regulatory integrations.
-   Role restrictions and complete audit trail.

The platform must not assume that a general retail workflow satisfies
pharmacy regulations.

### 16.5 Wholesale and B2B {#165-wholesale-and-b2b}

-   Customer-specific price lists.
-   Quantity breaks and tier pricing.
-   Minimum order quantities.
-   Credit terms and credit limits.
-   Quotations and sales orders.
-   Partial fulfilment and backorders.
-   Delivery notes.
-   Bulk order import.
-   Account statements.
-   Sales representative attribution.
-   Customer portal as a later capability.

### 16.6 Repair and service businesses {#166-repair-and-service-businesses}

-   Service tickets and work orders.
-   Device/equipment details and serial numbers.
-   Diagnosis and estimate.
-   Customer approval.
-   Parts consumption.
-   Technician assignment.
-   Repair status tracking.
-   Warranty and service history.
-   Pickup/delivery status.
-   Service invoice and payment.

### 16.7 Gym, club and membership businesses {#167-gym-club-and-membership-businesses}

-   Membership plans.
-   Membership start/end and renewal.
-   Recurring billing integration.
-   Member profiles.
-   Check-in and access integration.
-   Class/session booking.
-   Attendance.
-   Freeze, cancellation and renewal workflows.
-   Member offers and communications.

------------------------------------------------------------------------

## 17. Omnichannel and Order Management {#17-omnichannel-and-order-management}

-   Central order view across channels.
-   Online store integration.
-   Marketplace integration.
-   Click and collect.
-   Buy online, return in store.
-   Ship from store.
-   Store fulfilment and picking.
-   Delivery and shipment tracking.
-   Order allocation by stock availability.
-   Customer and inventory synchronization.
-   Channel-specific pricing and tax.
-   Order status webhooks.
-   Duplicate and conflict handling.
-   Returns across supported channels.

------------------------------------------------------------------------

## 18. Reporting, Analytics and Dashboards {#18-reporting-analytics-and-dashboards}

### 18.1 Standard reports {#181-standard-reports}

-   Daily, weekly, monthly and custom-period sales.
-   Gross sales, net sales, tax and discounts.
-   Gross margin and profit estimates based on configured costs.
-   Sales by product, category, brand and variant.
-   Sales by employee, cashier, register and branch.
-   Sales by hour, day and channel.
-   Payment method summary.
-   Refund and return analysis.
-   Discount and promotion analysis.
-   Inventory on hand and valuation.
-   Stock movement and adjustment.
-   Low-stock and reorder report.
-   Expiry and aging report.
-   Purchase and supplier report.
-   Customer lifetime value and repeat purchase.
-   Accounts receivable/payable aging.
-   Expense summary.
-   Tax reports.
-   Shift and cash reconciliation reports.

### 18.2 Dashboard and report builder {#182-dashboard-and-report-builder}

-   Role-based dashboards.
-   Date and location filters.
-   Saved filters and views.
-   Drill-down from KPI to source transactions.
-   Custom report builder for authorized users.
-   Export to CSV, XLSX and PDF.
-   Scheduled reports.
-   Dashboard widgets.
-   Comparison with previous period and targets.
-   Clear definitions for every KPI.

Reports must respect tenant and user permissions. Financial metrics must
clearly distinguish actual values from estimates or AI forecasts.

------------------------------------------------------------------------

## 19. AI Intelligence and Copilot {#19-ai-intelligence-and-copilot}

AI is a first-class capability, but it must operate within permissions,
data boundaries and approval policies.

### 19.1 AI business assistant {#191-ai-business-assistant}

Allow authorized users to ask natural-language questions such as:

-   What were sales yesterday?
-   Which products have declining sales?
-   Why did gross margin decrease?
-   Which branches are below target?
-   What stock should we reorder?
-   Which customers have not returned recently?

The assistant should:

-   Identify the user\'s tenant and permitted data scope.
-   Translate questions into approved, read-only analytics queries or
    tools.
-   Show the date range, filters and data sources used.
-   Provide figures that can be traced to reports or transactions.
-   Explain uncertainty and avoid inventing missing data.
-   Ask for clarification when the request is ambiguous.
-   Never expose data from another tenant or unauthorized branch.

### 19.2 AI forecasting and recommendations {#192-ai-forecasting-and-recommendations}

-   Sales and demand forecasting.
-   Inventory depletion prediction.
-   Reorder recommendations.
-   Seasonal and trend analysis.
-   Price and margin recommendations.
-   Customer churn and repeat-purchase signals.
-   Product affinity and cross-sell recommendations.
-   Staffing demand suggestions.
-   Promotion performance recommendations.

Forecasts must show the forecast period, assumptions,
confidence/uncertainty and historical basis. Do not present predictions
as guaranteed outcomes.

### 19.3 AI automation and content assistance {#193-ai-automation-and-content-assistance}

-   Draft purchase orders from suggested replenishment.
-   Draft promotional campaigns.
-   Generate product descriptions.
-   Categorize imported products.
-   Extract supplier invoice data.
-   Summarize business performance.
-   Draft customer communication.
-   Generate scheduled management summaries.

### 19.4 AI anomaly and risk detection {#194-ai-anomaly-and-risk-detection}

-   Unusual refunds.
-   Excessive discounts.
-   Abnormal void/cancel patterns.
-   Unusual cashier activity.
-   Cash variance patterns.
-   Unexpected stock adjustments.
-   Suspicious transaction patterns.
-   Unusual sales or margin changes.

AI risk flags must be explainable and treated as signals for review, not
proof of wrongdoing.

### 19.5 AI action controls {#195-ai-action-controls}

-   Read-only analysis is the default.
-   Every tool/action must enforce the same permissions as the
    application.
-   Refunds, voids, price changes, stock adjustments, payments, purchase
    approvals and other sensitive actions require explicit
    authorization.
-   Configurable human approval is required for high-impact actions.
-   Show a preview of proposed changes before execution.
-   Record user request, AI recommendation, approval, execution result
    and audit metadata.
-   Support cancellation and recovery where technically possible.
-   Never allow prompt injection or untrusted product/customer content
    to override system permissions.
-   Protect personal, payment and confidential data from unauthorized
    model access.
-   Provide tenant-level AI enablement, provider configuration, usage
    limits and audit controls.

### 19.6 AI technical approach {#196-ai-technical-approach}

-   Dedicated AI orchestration layer.
-   Provider abstraction to avoid hard dependency on one model vendor.
-   Approved tools for reports, search and permitted business actions.
-   Retrieval from tenant-authorized business data only.
-   Structured outputs and schema validation.
-   Evaluation datasets for accuracy and safety.
-   Cost, latency and token usage monitoring.
-   Human feedback and correction workflow.
-   Prompt/version management.
-   AI feature flags and tenant-level controls.

------------------------------------------------------------------------

## 20. Offline POS and Synchronization {#20-offline-pos-and-synchronization}

Offline operation is a core requirement for physical POS usage.

### 20.1 Offline capabilities {#201-offline-capabilities}

Subject to locally available and permitted data, support:

-   Open the POS application while disconnected.
-   Search cached products and prices.
-   Create sales and receipts.
-   Record supported cash transactions.
-   Queue transactions securely for synchronization.
-   Display offline status clearly.
-   Restrict operations that cannot safely be completed offline, such as
    unverified card payments or real-time account checks.
-   Configure maximum offline duration and transaction limits.

### 20.2 Synchronization {#202-synchronization}

-   Durable local transaction queue.
-   Unique transaction IDs generated safely on the device.
-   Idempotent server ingestion.
-   Retry with backoff.
-   Sync status and failure reason.
-   Conflict detection and defined resolution policy.
-   Device identity and register attribution.
-   Safe recovery after app/browser restart.
-   Duplicate prevention.
-   Reconciliation screen for unresolved transactions.
-   Audit trail for synchronization events.

The system must define which data is authoritative when offline changes
conflict with server-side changes. Financial transactions must never be
silently discarded or duplicated.

### 20.3 Offline security {#203-offline-security}

-   Secure local storage appropriate to the platform.
-   Minimize cached customer and sensitive data.
-   Device/session revocation strategy.
-   Local data expiry and secure logout behavior.
-   Encryption where supported by the platform.
-   Clear handling for lost or stolen devices.

------------------------------------------------------------------------

## 21. Hardware and Peripheral Integrations {#21-hardware-and-peripheral-integrations}

Provide a hardware abstraction/integration layer for:

-   USB, Bluetooth and network barcode scanners.
-   Thermal receipt printers.
-   A4 printers.
-   Cash drawers.
-   Customer-facing displays.
-   Payment terminals.
-   Weighing scales.
-   Barcode and shelf-label printers.
-   Kitchen printers.
-   RFID readers.
-   Tablet and mobile device peripherals.

Requirements:

-   Device setup and test utility.
-   Device-to-register assignment.
-   Printer templates and routing.
-   Connection and health status where available.
-   Error handling and retry.
-   Platform-specific integration documentation.
-   Avoid coupling core sales logic to one hardware vendor.

Hardware compatibility must be tested against a documented device
matrix. Browser/PWA limitations must be clearly communicated; use a
supported desktop agent or native application where direct hardware
access is required.

------------------------------------------------------------------------

## 22. Payments, Tax and Country Localization {#22-payments-tax-and-country-localization}

### 22.1 Localization {#221-localization}

-   Multiple currencies.
-   Currency precision and rounding.
-   Multiple languages.
-   Time zones.
-   Local date, number and address formats.
-   Right-to-left language readiness.
-   Country and region configuration.
-   Country-specific invoice and receipt templates.

### 22.2 Tax engine {#222-tax-engine}

-   Tax-inclusive and tax-exclusive prices.
-   Multiple tax components.
-   Product/category tax mapping.
-   Customer/location-based tax rules.
-   Exemptions and reverse-charge scenarios where applicable.
-   Effective dates.
-   Tax rounding rules.
-   Tax reporting.
-   Tax configuration audit history.
-   Integration adapters for government systems where applicable.

### 22.3 Jurisdiction examples {#223-jurisdiction-examples}

Potential country-specific packs include:

-   India: GST, HSN/SAC, CGST/SGST/IGST, UPI, e-invoice and e-way bill
    integrations where applicable.
-   United States: state/local sales tax and tipping workflows.
-   United Kingdom: VAT and relevant Making Tax Digital integrations.
-   UAE: VAT and tax invoice requirements.
-   Canada: GST/HST/PST.
-   Australia: GST and ABN-related invoice details.

These are examples, not a claim that all legal requirements are covered.
Each country pack requires specialist validation and ongoing
maintenance.

------------------------------------------------------------------------

## 23. Notifications and Communication {#23-notifications-and-communication}

-   In-app notifications.
-   Email notifications.
-   SMS integration.
-   WhatsApp Business integration through approved providers.
-   Push notifications for supported apps.
-   Low-stock and expiry alerts.
-   Payment and subscription alerts.
-   Approval requests.
-   Shift and cash variance alerts.
-   Order status updates.
-   Customer receipts and reminders.
-   Notification templates and localization.
-   User preferences and consent management.
-   Delivery status and retry logs.

------------------------------------------------------------------------

## 24. SaaS Subscription and Platform Administration {#24-saas-subscription-and-platform-administration}

### 24.1 Subscription management {#241-subscription-management}

-   Plans and pricing.
-   Monthly and annual subscriptions.
-   Trial periods.
-   Module-based entitlements.
-   Branch, user, register and storage limits.
-   AI usage quotas.
-   Upgrade and downgrade.
-   Renewal and cancellation.
-   Payment failure and grace period.
-   Subscription invoices and payment history.
-   Plan feature comparison.
-   Usage metering and alerts.

### 24.2 Platform administration {#242-platform-administration}

-   Tenant directory and status.
-   Subscription and usage overview.
-   Support access with explicit authorization and audit.
-   Platform health dashboard.
-   Integration/provider configuration.
-   Feature flags.
-   Global configuration.
-   Support ticket/reference tracking (optional).
-   Tenant data export and deletion workflows.
-   Operational audit logs.

Support personnel must not have unrestricted access to tenant business
data. Any support access must be purpose-limited, time-bound where
possible and audited.

------------------------------------------------------------------------

## 25. API, Webhooks and Integration Platform {#25-api-webhooks-and-integration-platform}

-   Versioned REST APIs.
-   API authentication and scoped API keys/OAuth where appropriate.
-   Webhook subscriptions.
-   Signed webhook payloads.
-   Retry and delivery history.
-   Idempotency keys.
-   Rate limits and quotas.
-   API usage analytics.
-   Integration configuration per tenant.
-   Sandbox/test mode.
-   Import/export framework.
-   Developer documentation and examples.

Potential integrations:

-   Payment gateways and terminals.
-   Accounting platforms.
-   E-commerce platforms.
-   Marketplaces.
-   Shipping and delivery providers.
-   CRM and marketing tools.
-   Email, SMS and WhatsApp providers.
-   ERP systems.
-   Identity/SSO providers.
-   Government tax systems where applicable.

------------------------------------------------------------------------

## 26. Data Model and Data Management Principles {#26-data-model-and-data-management-principles}

The detailed schema will be produced during technical design. At
minimum, the domain model should account for:

-   Tenant, legal entity, business, branch, warehouse and register.
-   User, role, permission, device and session.
-   Product, variant, category, brand, barcode and price list.
-   Customer, address, loyalty account and consent.
-   Supplier, purchase order, receipt and supplier invoice.
-   Sale, sale line, order, payment, refund and return.
-   Tax rule, tax calculation and invoice.
-   Inventory balance, stock ledger, transfer, batch and serial number.
-   Employee, shift, attendance and commission.
-   Promotion, coupon and gift card.
-   Expense, accounting mapping and reconciliation.
-   Subscription, plan, entitlement and usage record.
-   Integration, webhook and API credential metadata.
-   AI request, tool execution, recommendation and approval.
-   Audit event and synchronization event.

### Data integrity requirements

-   Use stable identifiers and explicit tenant ownership.
-   Enforce tenant scope in application and database access paths.
-   Use database constraints for critical relationships and uniqueness.
-   Use transactions for checkout, inventory and payment state changes.
-   Maintain immutable or append-only records for financial and stock
    movements.
-   Use decimal-safe monetary calculations; never use binary
    floating-point for money.
-   Store currency and relevant precision with monetary values.
-   Record timestamps consistently in UTC and display in business
    timezone.
-   Preserve transaction-time snapshots of names, prices, taxes and
    discounts.
-   Define retention, archival, export and deletion policies.

------------------------------------------------------------------------

## 27. Non-Functional Requirements {#27-non-functional-requirements}

### 27.1 Performance {#271-performance}

Initial targets to validate through load testing:

-   Common POS interactions should feel immediate on supported hardware.
-   Typical product search should return within 500 ms under normal
    target load.
-   Standard dashboard/report queries should return within 3 seconds for
    normal data volumes, with asynchronous processing for heavy reports.
-   Checkout operations should minimize round trips and avoid
    unnecessary external dependencies.
-   Define and publish performance budgets for each supported device
    class.

These are target objectives, not guaranteed service levels until
validated.

### 27.2 Scalability {#272-scalability}

-   Support multiple tenants with different sizes and transaction
    volumes.
-   Scale application and worker capacity independently.
-   Use background processing for exports, notifications, integrations
    and AI tasks.
-   Apply tenant-level and global workload limits.
-   Prevent one tenant from starving others.
-   Support read optimization and caching without compromising
    transactional correctness.
-   Define partitioning/archival strategy based on measured data growth.

### 27.3 Availability and resilience {#273-availability-and-resilience}

-   Define service availability objectives and recovery objectives.
-   Health checks and graceful degradation.
-   Backups and tested restore procedures.
-   Disaster recovery plan.
-   Queue retry and dead-letter handling.
-   External provider timeout and circuit-breaker strategy.
-   Monitoring and alerting.
-   Maintenance and incident communication process.

### 27.4 Security and privacy {#274-security-and-privacy}

-   TLS in transit and encryption at rest.
-   Secrets management.
-   Least-privilege access.
-   Tenant isolation tests.
-   Secure coding and dependency scanning.
-   Audit logging.
-   Rate limiting and abuse prevention.
-   Secure file upload and malware scanning where appropriate.
-   Data minimization and retention controls.
-   Privacy request workflows.
-   Security incident response.
-   Regular vulnerability and penetration testing.
-   Applicable PCI, privacy and local regulatory obligations must be
    assessed for each deployment and integration.

### 27.5 Maintainability and observability {#275-maintainability-and-observability}

-   Modular domain boundaries.
-   Consistent API and error conventions.
-   Structured logs with correlation IDs.
-   Metrics and distributed tracing.
-   Centralized exception monitoring.
-   Database migration strategy.
-   Automated tests and CI/CD.
-   Feature flags and safe rollout.
-   Technical documentation and architecture decision records.

------------------------------------------------------------------------

## 28. Suggested Technical Architecture {#28-suggested-technical-architecture}

The following is a recommended starting point, subject to architecture
validation.

### 28.1 Frontend {#281-frontend}

-   Next.js, React and TypeScript for administration and business
    management.
-   React-based PWA for browser/tablet POS where suitable.
-   Flutter or another native-capable client for mobile/device-heavy
    workflows if required.
-   Shared design system and API client.
-   Offline local database and synchronization client for POS.

### 28.2 Backend {#282-backend}

-   Python and FastAPI.
-   Modular monolith initially, with explicit domain boundaries.
-   SQLAlchemy and managed database migrations.
-   Background workers for asynchronous workloads.
-   Versioned REST APIs and webhooks.

### 28.3 Data and infrastructure {#283-data-and-infrastructure}

-   PostgreSQL / managed PostgreSQL for transactional data.
-   Redis for caching, short-lived coordination and rate limiting.
-   S3-compatible object storage for documents, images and exports.
-   SQS or equivalent durable queue for asynchronous processing.
-   Search service only when product/search scale requires it.
-   AWS ECS/Fargate or equivalent container platform.
-   Load balancer, CDN, managed secrets, monitoring and centralized
    logs.

### 28.4 Architecture principles {#284-architecture-principles}

-   Start with a modular monolith; do not introduce microservices
    without a measured need.
-   Use a transactional outbox or equivalent reliable event publication
    pattern for important domain events.
-   Separate synchronous checkout paths from non-critical background
    work.
-   Use idempotency for payment, order ingestion and webhook processing.
-   Keep AI orchestration isolated from core transaction logic.
-   Treat external integrations as adapters behind stable internal
    interfaces.
-   Design database access and authorization around tenant and location
    scope.

------------------------------------------------------------------------

## 29. Testing and Quality Assurance {#29-testing-and-quality-assurance}

### 29.1 Test types {#291-test-types}

-   Unit tests for business rules.
-   API and integration tests.
-   End-to-end tests for critical workflows.
-   POS checkout and payment tests.
-   Inventory ledger and costing tests.
-   Tenant isolation and permission tests.
-   Offline and synchronization tests.
-   Hardware compatibility tests.
-   Performance and load tests.
-   Security and dependency tests.
-   Accessibility and responsive UI tests.
-   Localization and tax calculation tests.
-   Backup and restore tests.
-   AI quality, grounding and safety evaluations.

### 29.2 Critical end-to-end scenarios {#292-critical-end-to-end-scenarios}

1.  Create tenant, business, branch and register.
2.  Invite users and assign scoped permissions.
3.  Create product, variants, price and tax configuration.
4.  Complete cash sale and print/email receipt.
5.  Complete split payment using supported providers.
6.  Handle declined or timed-out payment without duplicate charge.
7.  Return an item and process an authorized refund.
8.  Receive purchase order and update inventory.
9.  Transfer stock between branches.
10. Perform stock count and approve variance.
11. Close register and reconcile cash.
12. Run branch and consolidated reports.
13. Complete sale while offline and sync exactly once.
14. Prevent one tenant from accessing another tenant\'s records.
15. Ask AI for a report and verify figures against source data.
16. Require approval before an AI-proposed sensitive action.
17. Handle tax, currency and rounding for configured jurisdiction.
18. Export tenant data and execute approved retention/deletion
    workflows.

------------------------------------------------------------------------

## 30. Implementation Roadmap {#30-implementation-roadmap}

Deliver the platform incrementally while keeping the final architecture
in view.

### Phase 0 --- Discovery and foundation {#phase-0--discovery-and-foundation}

-   Confirm target market and initial launch industries.
-   Confirm SaaS/self-hosted strategy.
-   Define domain model and tenancy.
-   Define design system and UI prototypes.
-   Define permissions and audit model.
-   Define offline strategy and payment provider strategy.
-   Create architecture decisions and delivery plan.

### Phase 1 --- Platform foundation {#phase-1--platform-foundation}

-   Tenant onboarding.
-   Authentication and authorization.
-   Business, legal entity and branch setup.
-   Roles and permissions.
-   Configuration engine.
-   Audit foundation.
-   Design system and navigation.

### Phase 2 --- Core POS {#phase-2--core-pos}

-   Product catalog.
-   Customer basics.
-   Register and shift management.
-   Checkout and sales.
-   Taxes and receipts.
-   Cash payments.
-   Payment-provider abstraction.
-   Returns and refunds.
-   Transaction search and history.

### Phase 3 --- Inventory and purchasing {#phase-3--inventory-and-purchasing}

-   Stock ledger.
-   Warehouses and transfers.
-   Stock counts and adjustments.
-   Suppliers.
-   Purchase orders and receiving.
-   Low-stock and reorder rules.
-   Inventory reports.

### Phase 4 --- Business management {#phase-4--business-management}

-   CRM and loyalty foundations.
-   Promotions.
-   Expenses and accounting integrations.
-   Employee and commission foundations.
-   Standard dashboards and reports.
-   Multi-branch management.

### Phase 5 --- Offline and device readiness {#phase-5--offline-and-device-readiness}

-   Local data store.
-   Offline transaction queue.
-   Synchronization and conflict handling.
-   Printer/scanner integration.
-   Device setup and diagnostics.
-   Hardware compatibility testing.

Offline and hardware foundations must be designed earlier even if this
phase completes their production implementation.

### Phase 6 --- Industry modules {#phase-6--industry-modules}

Prioritize modules based on validated customer demand. A sensible
initial sequence could be:

1.  Retail/grocery.
2.  Restaurant/food service.
3.  Salon/appointments.
4.  Wholesale/B2B.
5.  Other specialized modules.

### Phase 7 --- AI intelligence {#phase-7--ai-intelligence}

-   Read-only AI business assistant.
-   Natural-language reports.
-   AI invoice extraction.
-   Forecasting and recommendations.
-   Anomaly detection.
-   Approval-based action workflows.
-   AI monitoring and evaluation.

### Phase 8 --- SaaS and ecosystem {#phase-8--saas-and-ecosystem}

-   Subscription plans and billing.
-   Usage metering.
-   Integration marketplace foundations.
-   Developer portal and public API.
-   Enterprise administration.
-   Advanced localization and country packs.

------------------------------------------------------------------------

## 31. MVP Scope and Release Strategy {#31-mvp-scope-and-release-strategy}

The complete product vision is broad. The first commercial release
should prove that the core is reliable before adding every industry
module.

### Recommended first release

-   Multi-tenant onboarding.
-   Business, branch and register setup.
-   Authentication, roles and permissions.
-   Product catalog and barcode support.
-   Customer management.
-   POS checkout.
-   Cash and one or more validated payment integrations.
-   Taxes and receipt generation for the initial launch jurisdiction.
-   Sales history and refunds.
-   Basic inventory and stock movements.
-   Suppliers and basic purchasing.
-   Cash register opening/closing.
-   Core sales and inventory reports.
-   Audit logs.
-   Responsive green-themed UI.
-   Basic offline design and a clearly scoped offline capability.
-   API and integration foundations.

### Later releases

-   Advanced inventory costing and traceability.
-   Restaurant, salon, pharmacy and other industry modules.
-   Advanced accounting.
-   Loyalty, memberships and omnichannel.
-   Advanced hardware integrations.
-   AI forecasting and anomaly detection.
-   AI-assisted operational actions.
-   Enterprise and franchise capabilities.

------------------------------------------------------------------------

## 32. Acceptance Criteria and Definition of Done {#32-acceptance-criteria-and-definition-of-done}

A feature is complete only when:

-   Requirements and user permissions are documented.
-   UI follows the approved design system and responsive behavior.
-   Validation and error handling are implemented.
-   Tenant and location access restrictions are tested.
-   Audit requirements are implemented.
-   Unit and relevant integration/end-to-end tests pass.
-   Loading, empty, success and failure states are covered.
-   Logs and metrics are available for operationally important
    workflows.
-   Documentation and API contracts are updated.
-   No critical security or data-integrity issue remains open.
-   Performance is tested against the agreed target.
-   Product owner or designated reviewer accepts the workflow.

### Critical acceptance rules

-   A completed sale must create a consistent transaction and
    corresponding stock movements according to configured rules.
-   A failed or duplicated payment request must not result in duplicate
    charges or duplicate sales.
-   A refund must be linked to the original sale and follow
    authorization policy.
-   Stock movement history must be traceable.
-   Users must never access another tenant\'s data.
-   Offline transactions must synchronize without silent loss or
    duplication.
-   AI must not bypass user permissions or approval controls.
-   Financial records must not be silently overwritten.
-   Theme and UI must remain readable and accessible across supported
    screens.

------------------------------------------------------------------------

## 33. Open Product Decisions {#33-open-product-decisions}

The following decisions must be confirmed during product discovery
before implementation commitments are finalized:

1.  Launch country and first tax jurisdiction.
2.  Initial industry or industries for the first production release.
3.  SaaS only or SaaS plus self-hosted.
4.  Web/PWA, desktop wrapper, native mobile or a combination.
5.  Required offline duration and supported offline payment methods.
6.  Initial payment gateways and hardware models.
7.  Whether accounting is limited to integrations or includes a full
    double-entry ledger.
8.  Required languages and currencies at launch.
9.  Data residency and hosting regions.
10. Subscription pricing and usage limits.
11. Initial AI provider, data policy and AI usage limits.
12. Regulatory requirements for any specialized industry.

------------------------------------------------------------------------

## 34. Final Product Definition {#34-final-product-definition}

The product is a **Universal AI-Powered POS and Business Operations
Platform**.

It combines:

-   A fast, reliable POS and checkout engine.
-   Product, inventory, purchasing and supplier management.
-   Customer, loyalty and promotion management.
-   Employee, register and branch operations.
-   Financial and business reporting.
-   Industry-specific workflows.
-   Offline operation and hardware integrations.
-   Multi-tenant SaaS administration.
-   Country-specific tax and localization capabilities.
-   AI-powered insights, forecasting, anomaly detection and controlled
    automation.

The platform must be built around a universal core, optional industry
modules, configurable workflows and a shared AI intelligence layer.

**Visual identity requirement:** The UI must have a modern, premium SaaS
appearance based on a light green/green theme by default, with an orange
theme option. The design must be clean, spacious, responsive, accessible
and optimized for fast POS operations---not a dated, cluttered
cash-register interface.

**Guiding principle:** Build one extensible platform that adapts to
different businesses through configuration and modules, rather than
building separate POS products for every industry.
