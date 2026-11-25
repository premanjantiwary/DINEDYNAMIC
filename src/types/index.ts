// ============================================================================
// DINEDYNAMIC: CORE TYPE DEFINITIONS
// Standard: All monetary units are integer paise (1 INR = 100 paise)
// ============================================================================

export type Paise = number; // Always integer, >= 0

export type CategoryGroup = 'main' | 'beverage' | 'side' | 'dessert';

export interface MenuItem {
  id: string;
  name: string;
  pricePaise: Paise;
  categoryGroup: CategoryGroup;
  isVeg: boolean;
  bayesianRating: number; // Scale 1.0 to 5.0
}

export interface MealCombo {
  items: MenuItem[];
  totalCostPaise: Paise;
  combinedRating: number;
}

export interface VenueSearchFilter {
  userBudgetPaise: Paise;
  partySize: number;
  latitude: number;
  longitude: number;
  maxRadiusMeters: number;
  vibeTag?: string;
  includeTaxes: boolean;
}

export interface VenueSummary {
  id: string;
  slug: string;
  name: string;
  tagline: string;
  hubArea: string;
  distanceMeters: number;
  minSpendPaise: Paise;
  avgSpendPaise: Paise;
  billAccuracyScore: number;
  coverImageUrl: string;
  vibeTags: string[];
  optimalCombo: MealCombo | null;
}

export type ReservationStatus =
  | 'held'
  | 'confirmed'
  | 'seated'
  | 'completed'
  | 'cancelled'
  | 'expired'
  | 'no_show';

export interface ReservationHoldRequest {
  venueId: string;
  tableId: string;
  guestName: string;
  guestPhone: string;
  guestEmail: string;
  partySize: number;
  startTime: Date;
  endTime: Date;
  idempotencyKey: string;
}

export interface ReservationHoldResult {
  success: boolean;
  holdId?: string;
  reservationId?: string;
  expiresAt?: Date;
  checkInOtp?: string;
  error?: string;
}
