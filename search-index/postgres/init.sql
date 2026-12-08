-- Copyright Materialize, Inc. and contributors. All rights reserved.
--
-- Use of this software is governed by the Business Source License
-- included in the LICENSE file at the root of this repository.
--
-- As of the Change Date specified in that file, in accordance with
-- the Business Source License, use of this software will be governed
-- by the Apache License, Version 2.0.

-- The operational database of an online store. Product content, prices,
-- stock, and reviews live in separate tables, as they would in separate
-- services. Materialize reads them through change data capture.

CREATE TABLE brands (
    brand_id integer PRIMARY KEY,
    name     text NOT NULL
);

CREATE TABLE categories (
    category_id integer PRIMARY KEY,
    name        text NOT NULL
);

CREATE TABLE products (
    product_id  serial PRIMARY KEY,
    brand_id    integer NOT NULL REFERENCES brands,
    category_id integer NOT NULL REFERENCES categories,
    name        text NOT NULL,
    description text NOT NULL
);

CREATE TABLE prices (
    product_id integer PRIMARY KEY REFERENCES products ON DELETE CASCADE,
    price      numeric(10, 2) NOT NULL
);

CREATE TABLE inventory (
    product_id integer NOT NULL REFERENCES products ON DELETE CASCADE,
    warehouse  text NOT NULL,
    units      integer NOT NULL,
    PRIMARY KEY (product_id, warehouse)
);

CREATE TABLE reviews (
    review_id  serial PRIMARY KEY,
    product_id integer NOT NULL REFERENCES products ON DELETE CASCADE,
    rating     integer NOT NULL CHECK (rating BETWEEN 1 AND 5)
);

INSERT INTO brands VALUES
    (1, 'Northpeak'), (2, 'Tidewater'), (3, 'Ember & Oak'), (4, 'Voltline'),
    (5, 'Fernway');

INSERT INTO categories VALUES
    (1, 'Outdoor'), (2, 'Kitchen'), (3, 'Electronics'), (4, 'Home'),
    (5, 'Apparel');

INSERT INTO products (brand_id, category_id, name, description) VALUES
    (1, 1, 'Ridgeline 2-person tent', 'Lightweight freestanding backpacking tent with two doors, a full rain fly, and aluminum poles. Packs down small for long trails.'),
    (1, 1, 'Summit down sleeping bag', 'Mummy sleeping bag filled with 800-fill goose down, rated to minus seven degrees Celsius for cold alpine nights.'),
    (1, 5, 'Stormshell rain jacket', 'Waterproof breathable shell with taped seams, an adjustable hood, and pit zips for hiking in heavy rain.'),
    (1, 1, 'Trailhead trekking poles', 'Collapsible carbon fiber trekking poles with cork grips that take weight off your knees on steep descents.'),
    (2, 1, 'Drift insulated water bottle', 'Double-wall stainless steel bottle that keeps drinks cold for 24 hours or hot for 12. Leakproof lid.'),
    (2, 1, 'Current inflatable paddle board', 'Stable inflatable stand-up paddle board with a pump, paddle, and carry bag. Good for lakes and calm bays.'),
    (2, 5, 'Saltline swim shorts', 'Quick-dry swim trunks with a mesh liner and a zip pocket for keys at the beach.'),
    (3, 2, 'Hearth cast iron skillet', 'Pre-seasoned 30 cm cast iron pan that holds heat for searing steak and baking cornbread in the oven.'),
    (3, 2, 'Grove chef knife', 'Forged high-carbon steel chef knife with a walnut handle. Holds a sharp edge for slicing and dicing vegetables.'),
    (3, 2, 'Kiln pour-over coffee set', 'Ceramic pour-over dripper with a glass carafe and paper filters for a clean, bright cup of coffee.'),
    (3, 4, 'Timber end-grain cutting board', 'Thick end-grain maple board that is gentle on knife edges, with juice grooves and rubber feet.'),
    (3, 4, 'Woodsmoke scented candle', 'Soy wax candle that smells like a campfire, cedar, and vanilla. Burns for about 50 hours.'),
    (4, 3, 'Pulse noise-cancelling headphones', 'Over-ear wireless headphones with active noise cancellation and 30 hours of battery for flights and commutes.'),
    (4, 3, 'Arc portable power station', 'Battery power station with AC outlets and USB-C to run a laptop, lights, or a small fridge while camping.'),
    (4, 3, 'Beacon solar lantern', 'Rechargeable LED camping lantern with a built-in solar panel and a USB port to charge your phone.'),
    (4, 3, 'Spark smart thermostat', 'Wi-Fi thermostat that learns your schedule and lowers heating and cooling costs at home.'),
    (4, 3, 'Volt wireless earbuds', 'Water-resistant true wireless earbuds with a charging case, made for running and workouts.'),
    (5, 4, 'Moss linen duvet cover', 'Stonewashed linen duvet cover that stays cool in summer and gets softer with every wash.'),
    (5, 4, 'Canopy hanging planter', 'Macrame hanging planter with a ceramic pot for trailing houseplants near a sunny window.'),
    (5, 5, 'Meadow merino base layer', 'Soft merino wool long-sleeve base layer that regulates temperature and resists odor on multi-day hikes.'),
    (5, 5, 'Fieldwork canvas apron', 'Heavy waxed canvas apron with leather straps and tool pockets for the workshop or the kitchen.'),
    (5, 4, 'Hollow wool throw blanket', 'Chunky knit wool throw blanket for the sofa on cold evenings.'),
    (2, 2, 'Brine fermentation crock', 'Stoneware crock with weights and a water-seal lid for making sauerkraut, kimchi, and pickles.'),
    (1, 1, 'Basecamp camp stove', 'Two-burner propane camp stove with wind shields and push-button ignition for cooking at the campsite.');

INSERT INTO prices SELECT product_id, round((20 + random() * 280)::numeric, 2) FROM products;

INSERT INTO inventory
SELECT product_id, w, (random() * 40)::int
FROM products, unnest(ARRAY['east', 'west']) AS w;

INSERT INTO reviews (product_id, rating)
SELECT product_id, 3 + (random() * 2)::int FROM products, generate_series(1, 5);

-- Materialize needs the full old row of every update and delete.
ALTER TABLE brands REPLICA IDENTITY FULL;
ALTER TABLE categories REPLICA IDENTITY FULL;
ALTER TABLE products REPLICA IDENTITY FULL;
ALTER TABLE prices REPLICA IDENTITY FULL;
ALTER TABLE inventory REPLICA IDENTITY FULL;
ALTER TABLE reviews REPLICA IDENTITY FULL;

CREATE PUBLICATION mz_source FOR ALL TABLES;
