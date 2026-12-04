# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

"""Simulates store traffic: price changes, stock movements, and new reviews.

These are the frequent, small changes a store makes all day. None of them
touch the text a product is embedded from, so none of them should cost an
embedding.
"""

import random
import time

import psycopg
from common import PG_URL, connect


def random_change(pg: psycopg.Connection) -> None:
    row = pg.execute("SELECT product_id FROM products ORDER BY random() LIMIT 1").fetchone()
    if row is None:
        return
    (product_id,) = row
    kind = random.choice(["price", "stock", "stock", "review"])
    if kind == "price":
        pg.execute(
            "UPDATE prices SET price = round(price * (0.9 + random() * 0.2)::numeric, 2)"
            " WHERE product_id = %s",
            (product_id,),
        )
    elif kind == "stock":
        pg.execute(
            "UPDATE inventory SET units = greatest(0, units + %s)"
            " WHERE product_id = %s AND warehouse = %s",
            (random.randint(-5, 5), product_id, random.choice(["east", "west"])),
        )
    else:
        pg.execute(
            "INSERT INTO reviews (product_id, rating) VALUES (%s, %s)",
            (product_id, random.randint(1, 5)),
        )


def main() -> None:
    pg = connect(PG_URL)
    print("Simulating store traffic.", flush=True)
    while True:
        random_change(pg)
        time.sleep(random.uniform(0.2, 0.8))


if __name__ == "__main__":
    main()
