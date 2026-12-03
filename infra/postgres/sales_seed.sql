-- Demo "sales" database: small, deterministic, fake data only.
CREATE TABLE customers (id serial PRIMARY KEY, name text NOT NULL, email text NOT NULL, country text NOT NULL, signup_date date NOT NULL);
CREATE TABLE products  (id serial PRIMARY KEY, name text NOT NULL, category text NOT NULL, price numeric(10,2) NOT NULL);
CREATE TABLE orders    (id serial PRIMARY KEY, customer_id int REFERENCES customers(id), order_date date NOT NULL, status text NOT NULL, total_amount numeric(10,2) NOT NULL);
CREATE TABLE order_items (id serial PRIMARY KEY, order_id int REFERENCES orders(id), product_id int REFERENCES products(id), quantity int NOT NULL, unit_price numeric(10,2) NOT NULL);

INSERT INTO customers (name, email, country, signup_date)
SELECT 'Customer ' || g, 'customer' || g || '@example.com', (ARRAY['US','DE','IN','FR','BR'])[1 + g % 5], DATE '2024-01-01' + (g * 7 % 600)
FROM generate_series(1, 50) g;

INSERT INTO products (name, category, price)
SELECT 'Product ' || g, (ARRAY['hardware','software','services'])[1 + g % 3], round((10 + g * 7.5)::numeric, 2)
FROM generate_series(1, 12) g;

INSERT INTO orders (customer_id, order_date, status, total_amount)
SELECT 1 + g % 50, DATE '2025-01-01' + (g * 3 % 400), (ARRAY['completed','pending','cancelled','shipped'])[1 + g % 4], round((20 + (g * 13 % 480))::numeric, 2)
FROM generate_series(1, 200) g;

INSERT INTO order_items (order_id, product_id, quantity, unit_price)
SELECT 1 + g % 200, 1 + g % 12, 1 + g % 5, round((10 + (g % 12) * 7.5)::numeric, 2)
FROM generate_series(1, 400) g;
