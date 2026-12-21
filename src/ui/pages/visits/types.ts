export type VisitGpsVerdict = 'verified' | 'flagged' | 'low_confidence' | 'unverifiable'

export interface VisitGpsFlag {
  code: string
  reason: string
}

export interface VisitRecord {
  id: string
  apiId?: string
  repId?: string
  isUnplanned?: boolean
  rawStatus?: string
  plannedDateIso?: string
  notVisitedReason?: string
  rescheduleReason?: string
  originalPlannedDate?: string
  clientName: string
  clientName_ar?: string
  repName: string
  repName_ar?: string
  date: string
  date_ar?: string
  time: string
  detail: string
  detail_ar?: string
  status: string
  productsPresented: string[]
  samplesQuantity: number
  reactionEmoji: string
  reactionLabel: string
  notes: string
  nextVisitDate: string
  gpsVerified: boolean
  capturedAccuracy?: number | null
  gpsDistanceM?: number | null
  gpsVerdict?: VisitGpsVerdict
  gpsFlags?: VisitGpsFlag[]
  hcoName?: string
  outcome?: string
  locationStatus?: string
  isDoubleVisit?: boolean
  jointRepId?: string
  jointRepName?: string
  jointRepName_ar?: string
  jointVisitStatus?: 'Pending' | 'Accepted' | 'Rejected'
  invitationId?: string
  presentationImage?: string
  presentationImageId?: string
  presentationImageName?: string
  gpsCapturedAt?: string
  capOverrideById?: string
  capOverrideByName?: string
  capOverrideAt?: string
  capOverrideReason?: string
}
