/** Apps offered in the "New database" form: what people call them, and Odoo's name. */
export const ODOO_APPS: { label: string; module: string }[] = [
  { label: "Sales", module: "sale_management" },
  { label: "CRM", module: "crm" },
  { label: "Invoicing", module: "account" },
  { label: "Inventory", module: "stock" },
  { label: "Purchase", module: "purchase" },
  { label: "Manufacturing", module: "mrp" },
  { label: "Project", module: "project" },
  { label: "Timesheets", module: "hr_timesheet" },
  { label: "Employees", module: "hr" },
  { label: "Point of Sale", module: "point_of_sale" },
  { label: "Website", module: "website" },
  { label: "eCommerce", module: "website_sale" },
];

export const ODOO_VERSIONS = ["19.0", "18.0", "17.0"];

/** "sale_management" -> "Sales"; unknown technical names stay as they are. */
export function appLabel(module: string): string {
  return ODOO_APPS.find((a) => a.module === module)?.label ?? module;
}

/** Technical names by how they start, for apps the "New database" form does not offer under that name. */
const APP_PREFIXES: Record<string, string> = {
  account: "Accounting",
  appointment: "Appointments",
  approvals: "Approvals",
  barcodes: "Barcode",
  calendar: "Calendar",
  documents: "Documents",
  fleet: "Fleet",
  helpdesk: "Helpdesk",
  hr_attendance: "Attendances",
  hr_expense: "Expenses",
  hr_holidays: "Time Off",
  hr_leave: "Time Off",
  hr_payroll: "Payroll",
  hr_recruitment: "Recruitment",
  loyalty: "Discount & Loyalty",
  maintenance: "Maintenance",
  mass_mailing: "Email Marketing",
  planning: "Planning",
  pos: "Point of Sale",
  product: "Products",
  quality: "Quality",
  rental: "Rental",
  repair: "Repairs",
  res_partner: "Contacts",
  sale: "Sales",
  sale_subscription: "Subscriptions",
  sign: "Sign",
  spreadsheet: "Spreadsheet",
  stock_barcode: "Barcode",
  studio: "Studio",
  web_studio: "Studio",
};

/**
 * The app a module or model belongs to, by its name: "sale_stock" and "sale.order" -> "Sales".
 * Nothing when it is not one people know by name.
 */
export function appOf(technicalName: string): string | undefined {
  const words = technicalName.split(/[._]/);
  for (let n = words.length; n > 0; n--) {
    const prefix = words.slice(0, n).join("_");
    const app = APP_PREFIXES[prefix] ?? ODOO_APPS.find((a) => a.module === prefix)?.label;
    if (app) return app;
  }
  return undefined;
}

/** "Sales, Inventory" for a database's apps; "Base only" when none were chosen. */
export function appsText(modules: string[]): string {
  return modules.length ? modules.map(appLabel).join(", ") : "Base only";
}

/** 5242880 -> "5 MB". */
export function sizeText(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
  return `${Math.max(1, Math.round(bytes / 1024 ** 2))} MB`;
}

/** "used today", "used 3 days ago", "never used". */
export function usedText(lastUsed: number, now = Date.now()): string {
  if (!lastUsed) return "never used";
  const days = Math.floor((now - lastUsed) / 86_400_000);
  if (days <= 0) return "used today";
  if (days === 1) return "used yesterday";
  return `used ${days} days ago`;
}
