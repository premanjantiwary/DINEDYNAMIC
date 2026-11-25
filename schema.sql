-- ============================================================================
-- DINEDYNAMIC: MASTER DATABASE SCHEMA
-- PostgreSQL 16 + PostGIS Spatial Engine + Concurrency Exclusion Constraints
-- Currency Standard: All monetary amounts are BIGINT PAISE (1 INR = 100 paise)
-- ============================================================================

-- 1. Enable Required Extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "postgis";
CREATE EXTENSION IF NOT EXISTS "btree_gist"; -- Required for multi-column range exclusion constraints

-- ----------------------------------------------------------------------------
-- 2. Venues Table (Cafes & Restaurants)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS venues (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    tagline TEXT,
    description TEXT,
    phone TEXT NOT NULL,
    email TEXT,
    address TEXT NOT NULL,
    hub_area TEXT NOT NULL, -- e.g., 'Rajpur Road', 'Mussoorie Road', 'UPES Bidholi', 'Graphic Era'
    
    -- PostGIS Geodetic Coordinates (WGS84 Ellipsoid)
    location GEOGRAPHY(Point, 4326) NOT NULL,
    
    -- Ambience & Vibe Taxonomy
    vibe_tags TEXT[] NOT NULL DEFAULT '{}', -- e.g., 'mountain_view', 'quiet_study', 'rooftop', 'romantic'
    
    -- Verification & Accuracy Scoring
    is_verified BOOLEAN NOT NULL DEFAULT false,
    bill_accuracy_score NUMERIC(5,2) NOT NULL DEFAULT 100.00, -- Dynamic percentage based on user receipts
    verified_at TIMESTAMPTZ,
    
    -- Estimated Minimum Expenditure per Person (in Paise)
    min_spend_paise BIGINT NOT NULL CHECK (min_spend_paise > 0),
    avg_spend_paise BIGINT NOT NULL CHECK (avg_spend_paise >= min_spend_paise),
    
    -- Images & Media
    cover_image_url TEXT NOT NULL,
    gallery_urls TEXT[] NOT NULL DEFAULT '{}',
    
    -- Operations
    opening_time TIME NOT NULL,
    closing_time TIME NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- Spatial GiST Index for Sub-20ms Geodetic Proximity Queries
CREATE INDEX IF NOT EXISTS idx_venues_location ON venues USING GIST (location);
CREATE INDEX IF NOT EXISTS idx_venues_avg_spend ON venues (avg_spend_paise);
CREATE INDEX IF NOT EXISTS idx_venues_hub ON venues (hub_area);

-- ----------------------------------------------------------------------------
-- 3. Menu Categories
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS menu_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    venue_id UUID NOT NULL REFERENCES venues(id) ON DELETE CASCADE,
    name TEXT NOT NULL, -- e.g., 'Mains', 'Beverages', 'Sides & Desserts'
    category_group TEXT NOT NULL CHECK (category_group IN ('main', 'beverage', 'side', 'dessert')),
    display_order INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX IF NOT EXISTS idx_menu_categories_venue ON menu_categories (venue_id);

-- ----------------------------------------------------------------------------
-- 4. Menu Items (Input Feed for Knapsack Optimizer)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS menu_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    category_id UUID NOT NULL REFERENCES menu_categories(id) ON DELETE CASCADE,
    venue_id UUID NOT NULL REFERENCES venues(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT,
    
    -- Monetary Value in Paise
    price_paise BIGINT NOT NULL CHECK (price_paise > 0),
    
    -- Dietary flags
    is_veg BOOLEAN NOT NULL DEFAULT true,
    is_vegan BOOLEAN NOT NULL DEFAULT false,
    
    -- Quality & Bayesian Rating Stats
    rating_sum INT NOT NULL DEFAULT 5,
    rating_count INT NOT NULL DEFAULT 1,
    bayesian_score NUMERIC(3,2) GENERATED ALWAYS AS (
        -- Bayesian smoothed score: (C * m + rating_sum) / (C + rating_count)
        -- where C=5 prior reviews, m=4.0 global mean
        ROUND(((5.0 * 4.0 + rating_sum) / (5.0 + rating_count))::numeric, 2)
    ) STORED,
    
    is_available BOOLEAN NOT NULL DEFAULT true,
    price_verified_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX IF NOT EXISTS idx_menu_items_venue ON menu_items (venue_id);
CREATE INDEX IF NOT EXISTS idx_menu_items_price ON menu_items (price_paise);
CREATE INDEX IF NOT EXISTS idx_menu_items_category_group ON menu_items (category_id, price_paise);

-- ----------------------------------------------------------------------------
-- 5. Physical Table Inventory
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS table_inventory (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    venue_id UUID NOT NULL REFERENCES venues(id) ON DELETE CASCADE,
    table_label TEXT NOT NULL, -- e.g., 'Rooftop Table 4', 'Quiet Corner Booth 1'
    capacity INT NOT NULL CHECK (capacity BETWEEN 1 AND 20),
    ambience_type TEXT NOT NULL DEFAULT 'standard', -- 'rooftop', 'window', 'quiet_corner', 'garden'
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX IF NOT EXISTS idx_tables_venue ON table_inventory (venue_id);

-- ----------------------------------------------------------------------------
-- 6. Reservations (ACID Source of Truth with Exclusion Constraint)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reservations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    venue_id UUID NOT NULL REFERENCES venues(id) ON DELETE CASCADE,
    table_id UUID NOT NULL REFERENCES table_inventory(id) ON DELETE CASCADE,
    
    -- Customer Identity
    guest_name TEXT NOT NULL,
    guest_phone TEXT NOT NULL,
    guest_email TEXT NOT NULL,
    party_size INT NOT NULL CHECK (party_size > 0),
    
    -- Reservation Time Span (1.5 Hour Typical Dining Window)
    booking_window TSTZRANGE NOT NULL,
    
    -- State Machine: held -> confirmed -> seated -> completed | cancelled | expired | no_show
    status TEXT NOT NULL CHECK (
        status IN ('held', 'confirmed', 'seated', 'completed', 'cancelled', 'expired', 'no_show')
    ) DEFAULT 'held',
    
    -- Fast-path hold tracking (matching Redis holdId)
    hold_token UUID,
    hold_expires_at TIMESTAMPTZ,
    
    -- Check-in Verification TOTP (Prevents Merchant Disputes)
    check_in_otp TEXT NOT NULL,
    seated_at TIMESTAMPTZ,
    
    -- Financials & Performance Billing
    platform_fee_paise BIGINT NOT NULL DEFAULT 3500, -- ₹35 flat fee for verified seated party
    fee_settled BOOLEAN NOT NULL DEFAULT false,
    
    idempotency_key TEXT UNIQUE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

    -- MATHEMATICAL EXCLUSION CONSTRAINT (ABSOLUTE DOUBLE-BOOKING IMPOSSIBILITY)
    -- Enforces that no two non-terminal reservations can occupy the same physical table during overlapping time windows
    CONSTRAINT no_overlapping_table_bookings EXCLUDE USING gist (
        table_id WITH =,
        booking_window WITH &&
    ) WHERE (status IN ('held', 'confirmed', 'seated'))
);

CREATE INDEX IF NOT EXISTS idx_reservations_venue_status ON reservations (venue_id, status);
CREATE INDEX IF NOT EXISTS idx_reservations_window ON reservations USING GIST (booking_window);

-- ----------------------------------------------------------------------------
-- 7. Verified Bill Audit Logs (Anti-Gaming & Price Accuracy Engine)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bill_verifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reservation_id UUID NOT NULL REFERENCES reservations(id) ON DELETE CASCADE,
    venue_id UUID NOT NULL REFERENCES venues(id) ON DELETE CASCADE,
    predicted_cost_paise BIGINT NOT NULL,
    actual_billed_paise BIGINT NOT NULL,
    receipt_image_url TEXT,
    accuracy_delta_percent NUMERIC(5,2) GENERATED ALWAYS AS (
        ROUND((ABS(actual_billed_paise - predicted_cost_paise)::numeric / predicted_cost_paise::numeric) * 100.0, 2)
    ) STORED,
    is_flagged_for_review BOOLEAN DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- ----------------------------------------------------------------------------
-- 8. Seed Data: 3 Real Dehradun Anchor Cafes
-- ----------------------------------------------------------------------------
DO $$
DECLARE
    v1_id UUID := gen_random_uuid();
    v2_id UUID := gen_random_uuid();
    v3_id UUID := gen_random_uuid();
    c1_main UUID := gen_random_uuid();
    c1_bev UUID := gen_random_uuid();
    c2_main UUID := gen_random_uuid();
    c2_bev UUID := gen_random_uuid();
    c3_main UUID := gen_random_uuid();
    c3_bev UUID := gen_random_uuid();
    t1_id UUID := gen_random_uuid();
    t2_id UUID := gen_random_uuid();
    t3_id UUID := gen_random_uuid();
BEGIN
    -- 1. First Gear Cafe (Mussoorie Road)
    INSERT INTO venues (id, slug, name, tagline, description, phone, email, address, hub_area, location, vibe_tags, is_verified, bill_accuracy_score, min_spend_paise, avg_spend_paise, cover_image_url, opening_time, closing_time)
    VALUES (
        v1_id,
        'first-gear-cafe',
        'First Gear Café',
        'Clifftop Valley Vista & Himalayan Tea',
        'Iconic open-air wooden terrace overlooking Rajpur valley. Perfect for sunset tea and students.',
        '+919876543210',
        'contact@firstgear.in',
        'Khala Gaon, Mussoorie Road, Dehradun',
        'Mussoorie Road',
        ST_SetSRID(ST_MakePoint(78.0894, 30.3842), 4326)::geography,
        ARRAY['mountain_view', 'rooftop', 'sunset', 'student_budget'],
        true,
        98.50,
        7000,   -- ₹70 min
        13000,  -- ₹130 avg
        'https://images.unsplash.com/photo-1554118811-1e0d58224f24?auto=format&fit=crop&w=1200&q=80',
        '09:00:00',
        '21:00:00'
    );

    -- 2. Cafe Canto (Rajpur Road)
    INSERT INTO venues (id, slug, name, tagline, description, phone, email, address, hub_area, location, vibe_tags, is_verified, bill_accuracy_score, min_spend_paise, avg_spend_paise, cover_image_url, opening_time, closing_time)
    VALUES (
        v2_id,
        'cafe-canto',
        'Café Canto',
        'Aesthetic Study Nook & Artisan Roastery',
        'Quiet corner with high-speed Wi-Fi, power outlets, and single-origin pour-overs.',
        '+919876543211',
        'hello@cafecanto.in',
        'Rajpur Road, Near Jakhan, Dehradun',
        'Rajpur Road',
        ST_SetSRID(ST_MakePoint(78.0655, 30.3548), 4326)::geography,
        ARRAY['quiet_study', 'work_friendly', 'aesthetic', 'power_sockets'],
        true,
        99.20,
        6000,   -- ₹60 min
        11000,  -- ₹110 avg
        'https://images.unsplash.com/photo-1501339847302-ac426a4a7cbb?auto=format&fit=crop&w=1200&q=80',
        '08:30:00',
        '22:30:00'
    );

    -- 3. The Orchard (Dakpatti)
    INSERT INTO venues (id, slug, name, tagline, description, phone, email, address, hub_area, location, vibe_tags, is_verified, bill_accuracy_score, min_spend_paise, avg_spend_paise, cover_image_url, opening_time, closing_time)
    VALUES (
        v3_id,
        'the-orchard',
        'The Orchard Lounge',
        'Tibetan Garden Haven & Fairy Lights',
        'Lush outdoor garden dining famous for authentic steamed momos and Himalayan views.',
        '+919876543212',
        'reservations@theorchard.in',
        'Dakpatti, Rajpur, Dehradun',
        'Rajpur Road',
        ST_SetSRID(ST_MakePoint(78.0931, 30.3950), 4326)::geography,
        ARRAY['garden', 'mountain_view', 'romantic', 'sunset'],
        true,
        96.80,
        13000,  -- ₹130 min
        22000,  -- ₹220 avg
        'https://images.unsplash.com/photo-1525610553991-2bede1a236e2?auto=format&fit=crop&w=1200&q=80',
        '11:30:00',
        '22:00:00'
    );

    -- Seed Menu Categories
    INSERT INTO menu_categories (id, venue_id, name, category_group, display_order) VALUES
    (c1_main, v1_id, 'Quick Bites & Mains', 'main', 1),
    (c1_bev,  v1_id, 'Chai & Cold Brews', 'beverage', 2),
    (c2_main, v2_id, 'Artisan Toasts & Bakes', 'main', 1),
    (c2_bev,  v2_id, 'Specialty Coffee', 'beverage', 2),
    (c3_main, v3_id, 'Himalayan Mains & Momos', 'main', 1),
    (c3_bev,  v3_id, 'Herbal Teas & Coolers', 'beverage', 2);

    -- Seed Menu Items (Prices in Paise)
    -- First Gear
    INSERT INTO menu_items (category_id, venue_id, name, price_paise, is_veg, rating_sum, rating_count) VALUES
    (c1_main, v1_id, 'Mountain Cheese Maggi', 8000, true, 48, 10), -- ₹80, rating 4.5
    (c1_main, v1_id, 'Spicy Wai Wai Bowl', 7000, true, 45, 10),    -- ₹70, rating 4.3
    (c1_bev,  v1_id, 'Kulhad Masala Chai', 4000, true, 49, 10),    -- ₹40, rating 4.6
    (c1_bev,  v1_id, 'Iced Peach Lemonade', 6000, true, 46, 10);   -- ₹60, rating 4.4

    -- Cafe Canto
    INSERT INTO menu_items (category_id, venue_id, name, price_paise, is_veg, rating_sum, rating_count) VALUES
    (c2_main, v2_id, 'Artisanal Garlic Sourdough Toast', 6000, true, 49, 10), -- ₹60
    (c2_main, v2_id, 'Classic Grilled Cheese', 8000, true, 47, 10),          -- ₹80
    (c2_bev,  v2_id, 'Espresso Tonic', 5000, true, 48, 10),                   -- ₹50
    (c2_bev,  v2_id, 'Classic Cold Brew', 6000, true, 50, 10);                -- ₹60

    -- The Orchard
    INSERT INTO menu_items (category_id, venue_id, name, price_paise, is_veg, rating_sum, rating_count) VALUES
    (c3_main, v3_id, 'Steamed Tibetan Kothe Momos', 13000, true, 50, 10),  -- ₹130
    (c3_main, v3_id, 'Thukpa Noodle Soup Bowl', 14000, true, 48, 10),      -- ₹140
    (c3_bev,  v3_id, 'Fresh Ginger Lemon Honey Tea', 9000, true, 49, 10),  -- ₹90
    (c3_bev,  v3_id, 'Spiced Himalayan Spiced Cooler', 8000, true, 45, 10);-- ₹80

    -- Seed Tables
    INSERT INTO table_inventory (id, venue_id, table_label, capacity, ambience_type) VALUES
    (t1_id, v1_id, 'Rooftop Clifftop Table 1', 2, 'rooftop'),
    (t2_id, v2_id, 'Quiet Study Booth A', 2, 'quiet_corner'),
    (t3_id, v3_id, 'Garden Fairy Light Table 4', 2, 'garden');

END $$;
