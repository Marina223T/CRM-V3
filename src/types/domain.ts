import type { InvoiceRecord, InvoiceLineItem } from '@/ui/pages/invoices/mock-data'
import type { ClientRecord } from '@/ui/pages/clients/mock-data'
import type { VisitRecord } from '@/ui/pages/visits/types'

export type { InvoiceLineItem }

// ── Budgets ───────────────────────────────────────────────────────────────────
export type BudgetType = 'employee' | 'territory' | 'department' | 'activity'
export type BudgetPeriod = 'monthly' | 'quarterly' | 'yearly'
export type ExpenseCategory =
  | 'Transportation'
  | 'Business visits'
  | 'Approved promotional activities'
  | 'Operational expenses'
export type ExpenseStatus = 'Pending' | 'Approved' | 'Rejected'

export interface Budget {
  id: string
  name: string
  type: BudgetType
  targetEntity: string
  period: BudgetPeriod
  allocatedAmount: number
  notes?: string
  created_at: string
  updated_at?: string
}

export interface ExpenseRecord {
  id: string
  employeeName: string
  employeeId?: string
  territory: string
  category: ExpenseCategory
  amount: number
  date: string
  description: string
  relatedVisitId?: string
  relatedVisitClient?: string
  attachmentName?: string
  status: ExpenseStatus
  rejectionReason?: string
  created_at: string
  updated_at?: string
}

// ── Cash-In & Collections ─────────────────────────────────────────────────────
export interface CollectionInvoice {
  id: string
  invoiceNumber: string
  customerId: string
  customerName: string
  customerName_ar?: string
  warehouseId?: string
  warehouseName?: string
  warehouseName_ar?: string
  issueDate: string
  dueDate: string
  originalAmount: number
  currency: string
  repName: string
  repId?: string
  notes?: string
  status?: string
  needsReconciliation?: boolean
  reconciliationReason?: string
}

export interface InvoiceAllocation {
  invoiceId: string
  invoiceNumber: string
  allocatedAmount: number
  invoiceOriginalAmount: number
}

export type PaymentMethod = 'Cash'
export type PaymentStatus = 'Completed' | 'Voided'
export type InvoicePaymentStatus = 'Unpaid' | 'Partially Paid' | 'Paid' | 'Overdue'

export interface PaymentRecord {
  id: string
  receiptNumber: string
  customerId: string
  customerName: string
  customerName_ar?: string
  paymentDate: string
  amount: number
  currency?: string
  paymentMethod: PaymentMethod
  referenceNumber: string
  receivedBy: string
  status: PaymentStatus
  notes?: string
  allocations: InvoiceAllocation[]
  unallocatedAmount?: number
  created_at: string
  voidedAt?: string
  voidedBy?: string
  voidReason?: string
}

export interface InvoiceCalculatedSummary {
  invoice: CollectionInvoice
  paidAmount: number
  remainingBalance: number
  effectiveBalance: number
  isOverpaid: boolean
  overpaidAmount: number
  paymentStatus: InvoicePaymentStatus
  isOverdue: boolean
  daysOverdue: number
  allocationsCount: number
}

export interface CashInKpis {
  totalInvoiced: number
  totalCollected: number
  outstandingBalance: number
  overdueAmount: number
  collectionsThisMonth: number
}

// ── Invoices ──────────────────────────────────────────────────────────────────
export type ApprovalHistoryEntry = {
  action: 'Approved' | 'Rejected' | 'Resubmitted'
  actor: string
  timestamp: string
  reason?: string
}

export type StoredInvoice = InvoiceRecord & {
  id: string
  invoiceNumber: string
  customerId: string
  customerName: string
  originalAmount: number
  currency: string
  issueDate: string
  dueDate: string
  repId?: string
  items?: InvoiceLineItem[]
  updated_at?: string
  created_at?: string
  order_id?: string
  rejection_reason?: string
  approval_history?: ApprovalHistoryEntry[]
  paidAmount?: number
  remainingBalance?: number
  paymentStatus?: string
  overpaid?: boolean
  overpaidAmount?: number
  discountAmount?: number
  supplierName?: string
  paymentTerms?: string
  subtotal?: number
  totalDiscount?: number
  totalTax?: number
  rawImageUrl?: string
  needsReconciliation?: boolean
  reconciliationReason?: string
}

// ── Sell-Out ──────────────────────────────────────────────────────────────────
export interface SellOutRecord {
  id: string
  productName: string
  batchNumber: string
  quantity: number
  date: string
  customerId: string
  customerName: string
  repId: string
  repName: string
  notes?: string
}

export interface SellOutReportItem {
  productName: string
  productName_ar?: string
  quantity: number
}

export interface WarehouseSellOutReport {
  id: string
  reportingMonth: string
  warehouseId: string
  warehouseCode: string
  warehouseName: string
  warehouseName_ar?: string
  area: string
  area_ar?: string
  governorate: string
  governorate_ar?: string
  repId: string
  repName: string
  repName_ar?: string
  items: SellOutReportItem[]
  notes?: string
  submissionDate: string
  updatedAt?: string
}

// ── Warehouses ────────────────────────────────────────────────────────────────
export interface WarehouseBatchStock {
  batchNumber: string
  quantity: number
  expiryDate: string
  status: 'Healthy' | 'Low stock' | 'Expiring soon' | 'Expired'
}

export interface WarehouseProductStock {
  productName: string
  productName_ar?: string
  category: string
  quantity: number
  minThreshold: number
  batches: WarehouseBatchStock[]
  status: 'Healthy' | 'Low stock' | 'Critical' | 'Overstocked'
}

export interface Warehouse {
  id: string
  code: string
  name: string
  name_ar: string
  area: string
  area_ar: string
  governorate: string
  governorate_ar: string
  assignedRepName: string
  assignedRepName_ar?: string
  assignedRepId?: string
  status: 'Active' | 'Near Capacity' | 'Maintenance' | 'Inactive'
  warehouseType?: 'internal' | 'external_distributor_hub'
  capacityUnits: number
  currentStockUnits: number
  temperatureType: 'Ambient (15-25°C)' | 'Cold Chain (2-8°C)' | 'Dual Zone'
  address: string
  address_ar: string
  phone: string
  email: string
  products: WarehouseProductStock[]
  lastAuditDate: string
  updated_at?: string
}

// ── Stock Derived ─────────────────────────────────────────────────────────────
export type BatchExpiryStatus = 'expired' | 'critical' | 'warning' | 'healthy'

export interface DerivedBatch {
  id: string
  batch_no: string
  productName: string
  expiry_date: string
  initial_qty: number
  qty_physical: number
  qty_reserved: number
  qty_available: number
  qty_remaining: number
  days_to_expiry: number
  status: BatchExpiryStatus
  status_label: string
  status_color: 'grey' | 'rose' | 'amber' | 'green'
  is_fefo_first: boolean
  is_expired: boolean
}

export interface DerivedProductStock {
  name: string
  received: number
  sell_in: number
  sell_out: number
  in_warehouse: number
  reserved_qty: number
  in_market: number
  samples: number
  returns: number
  sellable_returns: number
  damaged_returns: number
  expired_returns: number
  adjustments: number
  transfers_rep: number
  sell_through_pct: number
  available_qty: number
  expired_qty: number
  expiring_90d_qty: number
  nearest_expiry_date: string | null
  batches: DerivedBatch[]
}

// ── Targets ───────────────────────────────────────────────────────────────────
export type TargetPeriod = 'Monthly' | 'Quarterly'
export type TargetStatus = 'In Progress' | 'Achieved' | 'Expired'

export interface SalesTarget {
  id: string
  name: string
  name_ar?: string
  repId: string
  repName: string
  repName_ar?: string
  period: TargetPeriod
  startDate: string
  endDate: string
  targetValue: number
  createdAt: string
  updatedAt?: string
}

export interface TargetProgressSummary {
  achievedAmount: number
  remainingAmount: number
  percent: number
  isAchieved: boolean
  daysLeft: number
  status: TargetStatus
}

// ── Visit Plans & Visits ──────────────────────────────────────────────────────
export interface VisitPlanStop {
  id: string
  clientName: string
  clientId?: string
  address: string
  priority: string
  purpose: string
  plannedTime: string
  plannedDate?: string
}

export type VisitPlanStatus =
  | 'Draft'
  | 'Pending Approval'
  | 'Approved'
  | 'Active'
  | 'Completed'
  | 'Suspended'
  | 'Rejected'

export type VisitFrequency = 'Daily' | 'Weekly' | 'Bi-weekly' | 'Monthly'

export interface VisitPlan {
  id: string
  name: string
  repName: string
  repId?: string
  startDate: string
  endDate: string
  frequency: VisitFrequency
  targetClients: string[]
  plannedProducts: string[]
  status: VisitPlanStatus
  stops: VisitPlanStop[]
  notes?: string
  updated_at?: string
  createdAt?: string
  createdBy?: string
  clientVisitCounts?: Record<string, number>
  rejectionReason?: string
  submittedAt?: string
  reviewedAt?: string
  reviewedBy?: string
  managerId?: string
  assignedApproverId?: string
  assignedApproverName?: string
  assignedApproverRole?: string
}

export type Customer = ClientRecord & { updated_at?: string; deleted_at?: string | null }

export type StoredVisit = VisitRecord & {
  updated_at?: string
  doctorId?: string
  clientId?: string
  repId?: string
  productCodes?: string[]
}

// ── Visit Alarms & Notifications ──────────────────────────────────────────────
export interface VisitAlarmDetails {
  doctorName: string
  doctorName_ar?: string
  doctorId?: string
  callNumber: string
  callNumberNumeric?: number
  coverage: string
  coveragePercentage?: number
  isOverdue: boolean
  frequency: string
  customerClass?: string
  scheduledDate?: string
  scheduledTime?: string
  visitId?: string
  repName?: string
  specialty?: string
  address?: string
}

export interface ActiveVisitAlarm {
  id: string
  visitId?: string
  planId?: string
  stopId?: string
  doctorId?: string
  doctorName: string
  scheduledDate: string
  scheduledTime?: string
  repName: string
  repId?: string
  details: VisitAlarmDetails
  createdAt: string
  snoozedUntil?: string
  dismissed: boolean
}

export type NotificationCategory =
  | 'invoices'
  | 'collections'
  | 'warehouses'
  | 'sell_out'
  | 'system'

export type NotificationPriority = 'critical' | 'warning' | 'info'

export interface NotificationItem {
  id: string
  title: string
  title_ar?: string
  message: string
  message_ar?: string
  category: NotificationCategory
  priority: NotificationPriority
  time: string
  timestamp: string
  unread: boolean
  targetPage?: string
  targetFilter?: string
  actionLabel?: string
  actionLabel_ar?: string
}
