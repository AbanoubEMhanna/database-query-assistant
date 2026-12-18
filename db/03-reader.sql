-- The only account the app uses. The app refuses to run on an account that can write.
CREATE ROLE reader LOGIN PASSWORD 'reader_demo';
REVOKE TEMPORARY ON DATABASE sales FROM PUBLIC;
GRANT SELECT ON products, orders, order_items TO reader;
-- No phone here: a column the reader cannot select never reaches the model or the results.
GRANT SELECT (id, name, city, segment, created_at) ON customers TO reader;
