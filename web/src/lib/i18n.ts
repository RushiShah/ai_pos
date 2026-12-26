import { DICTIONARIES } from "./languages";

/** English messages. Add a language by adding a dictionary with the same keys. */
const en = {
  "app.name": "POS platform",
  "common.loading": "Loading…",
  "common.empty": "Nothing here yet",
  "common.save": "Save",
  "common.saved": "Saved",
  "common.cancel": "Cancel",
  "common.close": "Close",
  "common.add": "Add",
  "common.edit": "Edit",
  "common.archive": "Archive",
  "common.name": "Name",
  "common.code": "Code",
  "common.status": "Status",
  "common.actions": "Actions",
  "common.email": "Email",
  "common.password": "Password",
  "common.filter": "Filter",
  "common.simulated": "Simulated",
  "table.previous": "Previous",
  "table.next": "Next",
  "table.pageOf": "Page {page} of {total}",
  "nav.home": "Home",
  "nav.products": "Products",
  "nav.sales": "Sales",
  "nav.orders": "Online orders",
  "nav.notifications": "Notifications",
  "nav.assistant": "Assistant",
  "nav.integrations": "Integrations",
  "nav.connections": "Connections",
  "nav.customers": "Customers",
  "nav.shifts": "Shifts",
  "nav.promotions": "Promotions",
  "nav.staff": "Staff",
  "nav.finance": "Finance",
  "nav.reports": "Reports",
  "nav.restaurant": "Restaurant",
  "nav.kitchen": "Kitchen",
  "nav.appointments": "Appointments",
  "nav.memberships": "Memberships",
  "nav.repairs": "Repairs",
  "nav.hotel": "Rooms",
  "nav.hardware": "Devices",
  "nav.support": "Help",
  "nav.wholesale": "Wholesale",
  "nav.pharmacy": "Pharmacy",
  "nav.labels": "Shelf labels",
  "nav.purchasing": "Purchasing",
  "nav.prices": "Price lists",
  "nav.taxes": "Taxes",
  "nav.stock": "Stock",
  "nav.organisation": "Organisation",
  "nav.users": "Users",
  "nav.roles": "Roles",
  "nav.approvals": "Approvals",
  "nav.settings": "Settings",
  "nav.modules": "Modules",
  "nav.billing": "Plan and billing",
  "nav.audit": "Audit log",
  "nav.security": "My security",
  "nav.signOut": "Sign out",
  "nav.dark": "Dark theme",
  "nav.menu": "Menu",
  "nav.skip": "Skip to content",
  "auth.signIn": "Sign in",
  "auth.signUp": "Create your business",
  "auth.createAccount": "Create account",
  "auth.forgot": "Forgot your password?",
  "auth.reset": "Send reset link",
  "auth.newPassword": "New password",
  "auth.choosePassword": "Choose your password",
  "auth.code": "Authenticator code",
  "auth.passwordHint": "At least 10 characters",
  "auth.businessName": "Business name",
  "auth.ownerName": "Your name",
  "auth.businessType": "Business type",
  "auth.country": "Country",
  "auth.currency": "Currency",
  "auth.timezone": "Time zone",
  "auth.locale": "Language and number format",
  "auth.haveAccount": "Already have an account? Sign in",
  "auth.newHere": "New here? Create your business",
  "auth.resetSent": "If that email has an account, a reset link is on its way.",
  "auth.done": "Password saved. You can sign in now.",
  "auth.devOutbox": "Email is simulated: read messages at /api/v1/dev/outbox",
};

export type Key = keyof typeof en;

export function t(key: Key, params: Record<string, string | number> = {}): string {
  return (DICTIONARIES[current]?.[key] ?? en[key] ?? key).replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? `{${name}}`));
}

let current = "en";

/** The language of this device. Screens are redrawn by LanguageRoot after it changes. */
export function setLanguage(code: string) {
  current = code;
}
export const language = () => current;

/** A till or receipt phrase in the current language; the English itself where there is no translation. */
export function tr(english: string): string {
  return DICTIONARIES[current]?.[english] ?? english;
}
